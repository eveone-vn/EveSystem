from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.proof import ProofForm, prove
from alerts.models import Incident
from audit.log import record
from audit.models import AuditEvent
from chat import listing
from chat.models import Chat
from core.params import choice_param, id_param, query_without_page, text_param
from inventory.models import Device, Site
from masking.secrets import redact
from work.models import Task

from . import documents, export, index, words
from .forms import DocumentForm, PageForm
from .links import pages_linking, resolve, titles_of
from .markdown import render as render_markdown
from .models import FOLLOWS, KEEP_DELETED, Document, Entry, Kind, NotForAi, Page
from .sources import GROUPS, device_facts, site_facts

PER_PAGE = 20
# Nhóm trò chuyện trên trang chính, tìm riêng vì nội dung đã mã hoá.
CHATS, MOST_CHATS = "tro-chuyen", 3
RELATED = 8
SHORT = ("kind", "object_id", "title")


def _pages(request):
    return Page.every.seen_by(request.user).alive()


def _hidden_from_ai(kind, pk):
    return NotForAi.objects.filter(kind=kind, object_id=str(pk)).exists()


@never_cache
@require_safe
def home(request):
    text = text_param(request, "tim")
    group = choice_param(request, "loai", [CHATS, *(slug for slug, _, _ in GROUPS)])
    if group == CHATS:
        return _chats(request, text)
    kinds = next((kinds for slug, _, kinds in GROUPS if slug == group), None)
    if not text and not kinds:
        # Chưa gõ gì thì hiện thứ vừa ghi, không hiện kế hoạch, ngày hết hạn của tương lai.
        kinds = (Kind.PAGE, Kind.DOCUMENT, Kind.TASK)
    entries, terms = index.search(text, kinds, user=request.user)
    page = Paginator(entries, PER_PAGE).get_page(request.GET.get("trang"))
    top = {
        str(pk)
        for pk in Page.every.seen_by(request.user)
        .alive()
        .filter(is_pinned=True)
        .values_list("pk", flat=True)
    }
    bodies = index.bodies(page)
    for entry in page:
        entry.url = index.url_of(entry)
        entry.snippet = words.snippet(words.tidy(bodies[entry.pk]), terms)
        entry.is_pinned = entry.kind == Kind.PAGE and entry.object_id in top
    context = _sides(request.user) | {
        "text": text,
        "group": group,
        "page": page,
        "query": query_without_page(request),
        "found_most": len(entries) == index.MOST,
    }
    if text and not group:
        # Trò chuyện đã mã hoá, không nằm trong chỉ mục nên tìm riêng.
        context["chats"] = listing.find(request.user, text, most=MOST_CHATS)[0]
    return render(request, "brain/home.html", context)


def _sides(user):
    """Cột phải: loại trang kèm số lượng, trang đã ghim."""
    groups = index.counts(user)
    return {
        "groups": groups,
        "total": sum(count for _, _, count in groups),
        "chat_count": Chat.objects.filter(user=user).count(),
        "pinned": Page.every.seen_by(user).alive().filter(is_pinned=True),
    }


def _chats(request, text):
    """Lịch sử trò chuyện của chính người đang xem."""
    rows = Chat.objects.filter(user=request.user).defer("labels").order_by("-updated_at")
    chats = listing.find(request.user, text)[0] if text else rows
    context = _sides(request.user) | {
        "text": text,
        "group": CHATS,
        "page": Paginator(chats, PER_PAGE).get_page(request.GET.get("trang")),
        "query": query_without_page(request),
    }
    return render(request, "brain/home.html", context)


def _notes(user, **where):
    notes = (
        Page.every.seen_by(user)
        .alive()
        .filter(**where)
        .order_by("-is_pinned", "-updated_at")[:RELATED]
    )
    for note in notes:
        note.html = render_markdown(note.body, resolve(note.body, user))
    return notes


@never_cache
@require_safe
def device_view(request, pk):
    device = get_object_or_404(Device.objects.select_related("site"), pk=pk)
    linking = pages_linking([device.name], request.user).exclude(device=device)[:RELATED]
    context = {
        "kind": Kind.DEVICE,
        "thing": device,
        "facts": device_facts(device),
        "notes": _notes(request.user, device=device),
        "note_query": f"thiet-bi={device.pk}",
        "tasks": _tasks(device=device),
        "incidents": _incidents(device=device),
        "linking": linking,
        "neighbours": Device.objects.filter(site=device.site, is_active=True).exclude(pk=pk)[
            :RELATED
        ],
        "plans": device.plans.filter(is_active=True)[:RELATED],
        "expiries": device.expiries.filter(is_active=True)[:RELATED],
        "source_url": device.get_absolute_url(),
        "auto": _auto(Kind.CONFIG, device_id=device.pk),
        "not_for_ai": _hidden_from_ai(Kind.DEVICE, pk),
    }
    return render(request, "brain/thing.html", context)


def _auto(*kinds, **where):
    found = Entry.objects.filter(kind__in=kinds, part=0, **where).order_by("kind", "title")
    return [
        {"title": entry.title, "url": index.url_of(entry)} for entry in found.only(*SHORT)[:RELATED]
    ]


@never_cache
@require_safe
def site_view(request, pk):
    site = get_object_or_404(Site, pk=pk)
    context = {
        "kind": Kind.SITE,
        "thing": site,
        "facts": site_facts(site),
        "notes": _notes(request.user, site=site),
        "note_query": f"dia-diem={site.pk}",
        "tasks": _tasks(site=site),
        "incidents": _incidents(site=site),
        "linking": pages_linking([site.name], request.user).exclude(site=site)[:RELATED],
        "devices": site.devices.filter(is_active=True),
        "auto": _auto(Kind.DIAGRAM, Kind.SUBNET, site_id=site.pk),
        "plans": site.plans.filter(is_active=True)[:RELATED],
        "expiries": site.expiries.filter(is_active=True)[:RELATED],
        "not_for_ai": _hidden_from_ai(Kind.SITE, pk),
    }
    return render(request, "brain/thing.html", context)


AUTO = {
    Kind.DIAGRAM: "Mở sơ đồ",
    Kind.SUBNET: "Mở dải IP",
    Kind.CONFIG: "Xem các bản cấu hình",
}


@never_cache
@require_safe
def auto_view(request, kind, pk):
    """Trang tự sinh chỉ có chữ: sơ đồ, dải IP, cấu hình đã ẩn bí mật."""
    rows = Entry.objects.filter(kind=kind, object_id=str(pk)).order_by("part")
    first = rows.select_related("device", "site").first()
    source = {
        Kind.DIAGRAM: f"{reverse('so-do')}?dia-diem={pk}",
        Kind.SUBNET: f"{reverse('ip')}?dai={pk}",
        Kind.CONFIG: reverse("cau-hinh", args=[pk]),
    }[kind]
    if first is None:
        # Địa điểm chưa khai gì trên sơ đồ thì không có chữ nào để hiện.
        return redirect(source)
    parts = Paginator(rows, 10).get_page(request.GET.get("trang"))
    above = FOLLOWS.get(kind)
    context = {
        "kind": kind,
        "pk": pk,
        "title": first.title,
        "about": first,
        "parts": parts,
        "source_url": source,
        "source_name": AUTO[kind],
        "is_config": kind == Kind.CONFIG,
        "linking": pages_linking([first.title], request.user)[:RELATED],
        "not_for_ai": _hidden_from_ai(kind, pk),
        "closed_by": above and _hidden_from_ai(above, pk) and Kind(above).label,
    }
    return render(request, "brain/auto.html", context)


def _tasks(**where):
    tasks = list(Task.objects.kept().with_day().filter(**where).order_by("-day", "-id")[:5])
    for task in tasks:
        task.safe_title, task.safe_result = redact(task.title), redact(task.result)
    return tasks


def _incidents(**where):
    incidents = list(Incident.objects.filter(**where)[:RELATED])
    for incident in incidents:
        incident.safe_title = redact(incident.title)
    return incidents


@never_cache
@require_safe
def page_view(request, pk):
    page = get_object_or_404(_pages(request).select_related("author", "device", "site"), pk=pk)
    context = {
        "page": page,
        "html": render_markdown(page.body, resolve(page.body, request.user)),
        "versions": page.versions.select_related("author").defer("body")[:20],
        "linking": pages_linking(titles_of(page), request.user, skip=page.pk)[:RELATED],
        "not_for_ai": _hidden_from_ai(Kind.PAGE, pk),
        "kind": Kind.PAGE,
    }
    return render(request, "brain/page.html", context)


@never_cache
@require_safe
def version_view(request, pk, number):
    page = get_object_or_404(_pages(request), pk=pk)
    version = get_object_or_404(page.versions.select_related("author"), number=number)
    html = render_markdown(version.body, resolve(version.body, request.user))
    return render(request, "brain/version.html", {"page": page, "version": version, "html": html})


def _new_page(request):
    page = Page(title=text_param(request, "ten", 150))
    if request.method == "POST":
        page.owner = request.user if "rieng" in request.POST else None
        return page
    if "nhap" in request.GET and (draft := request.session.get("tro-chuyen-nhap")):
        # Câu trả lời của trợ lý, anh vừa bấm Lưu thành ghi chú.
        page.title, page.body, page.owner = draft["title"], draft["body"], request.user
    if (pk := id_param(request, "thiet-bi")) and (device := Device.objects.filter(pk=pk).first()):
        page.device, page.title = device, page.title or f"Ghi chú {device.name}"
    elif (pk := id_param(request, "dia-diem")) and (site := Site.objects.filter(pk=pk).first()):
        page.site, page.title = site, page.title or f"Ghi chú {site.name}"
    return page


@never_cache
@require_http_methods(["GET", "POST"])
def page_edit(request, pk=None):
    preview = None
    with transaction.atomic():
        rows = _pages(request).select_for_update()
        page = get_object_or_404(rows, pk=pk) if pk else _new_page(request)
        current, name = page.number, page.title if pk else ""
        form = PageForm(request.POST or None, instance=page, initial={"base": current})
        if request.method == "POST" and form.is_valid():
            if "xem-truoc" in request.POST:
                body = form.cleaned_data["body"]
                preview = render_markdown(body, resolve(body, request.user))
            elif pk and form.cleaned_data["base"] != current:
                # Trang vừa được sửa ở tab hoặc máy khác. Giữ chữ đang gõ, để người dùng quyết.
                form.data = form.data.copy()
                form.data["base"] = current
                form.add_error(
                    None,
                    f"Trang này vừa được lưu bản {current} ở nơi khác. Mở lịch sử sửa để xem. "
                    "Bấm Lưu lần nữa thì nội dung dưới đây thành bản mới, bản kia vẫn còn.",
                )
            elif pk and not form.has_changed():
                messages.success(request, "Trang không có gì thay đổi")
                return redirect(page)
            else:
                saved = _save(request, form)
                if saved:
                    messages.success(request, f"Đã lưu {saved.title}, bản {saved.number}")
                    return redirect(saved)
    context = {"form": form, "page": page if pk else None, "name": name, "preview": preview}
    return render(request, "brain/page_form.html", context)


def _save(request, form):
    try:
        with transaction.atomic():
            page = form.save(commit=False)
            page.save_version(request.user, form.cleaned_data["summary"])
            return page
    except IntegrityError:
        form.add_error("title", "Đã có trang tên này")
        return None


@require_POST
def version_restore(request, pk, number):
    with transaction.atomic():
        page = get_object_or_404(_pages(request).select_for_update(), pk=pk)
        version = get_object_or_404(page.versions, number=number)
        # Chỉ lấy lại nội dung. Tên giữ như hiện tại để không trùng với trang khác.
        page.body = version.body
        page.save_version(request.user, f"Khôi phục bản {number}")
    messages.success(request, f"Đã lấy lại nội dung bản {number}, lưu thành bản {page.number}")
    return redirect(page)


@require_POST
def page_pin(request, pk):
    with transaction.atomic():
        page = get_object_or_404(_pages(request).select_for_update(), pk=pk)
        page.is_pinned = request.POST.get("ghim") == "1"
        page.save()
    messages.success(request, "Đã ghim trang" if page.is_pinned else "Đã bỏ ghim")
    return redirect(page)


@require_POST
def page_share(request, pk):
    """Trang riêng thành trang chung. Không có chiều ngược lại vì người khác có thể đã đọc."""
    try:
        with transaction.atomic():
            page = get_object_or_404(_pages(request).select_for_update(), pk=pk, owner=request.user)
            page.owner = None
            page.save()
    except IntegrityError:
        messages.error(request, "Đã có trang chung tên này. Đổi tên trang rồi chia sẻ lại")
        return redirect("sb-trang", pk)
    messages.success(request, f"Mọi người đã thấy được trang {page.title}")
    return redirect(page)


@require_POST
def not_for_ai(request, kind, pk):
    """Đánh dấu hoặc bỏ đánh dấu không gửi cho AI."""
    if kind not in (Kind.DEVICE, Kind.SITE, Kind.PAGE, Kind.DOCUMENT, *AUTO):
        raise Http404
    entry = get_object_or_404(index.open_to(request.user), kind=kind, object_id=pk, part=0)
    if request.POST.get("chan") == "1":
        _, changed = NotForAi.objects.get_or_create(kind=kind, object_id=pk)
        text = "không gửi cho AI"
    else:
        changed = NotForAi.objects.filter(kind=kind, object_id=pk).delete()[0]
        text = "được gửi cho AI sau khi anh xem bản đã che"
    if changed:
        name = f"riêng số {pk}" if entry.owner_id else entry.title
        record(AuditEvent.Action.UPDATE, f"Trang Second Brain {name}: {text}")
    messages.success(request, f"{entry.title}: {text}")
    return redirect(index.url_of(entry))


@never_cache
@require_http_methods(["GET", "POST"])
def document_add(request):
    form = DocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            data, document = documents.prepare(form.cleaned_data["file"])
            same = Document.objects.alive().filter(digest=document.digest).first()
            if same:
                messages.success(request, f"File này đã có, tên là {same.name}")
                return redirect(same)
            document.note, document.author = form.cleaned_data["note"], request.user
            with transaction.atomic():
                documents.store(data, document)
        except documents.DocumentProblem as problem:
            form.add_error("file", str(problem))
        except IntegrityError:
            form.add_error("file", "File này vừa được tải lên ở nơi khác")
        else:
            messages.success(request, f"Đã lưu {document.name}")
            return redirect(document)
    return render(request, "brain/document_form.html", {"form": form})


@never_cache
@require_safe
def document_view(request, pk):
    document = get_object_or_404(Document.objects.alive().select_related("author"), pk=pk)
    parts = Paginator(document.parts, 10).get_page(request.GET.get("trang"))
    context = {
        "document": document,
        "parts": parts,
        "linking": pages_linking([document.name], request.user)[:RELATED],
        "not_for_ai": _hidden_from_ai(Kind.DOCUMENT, pk),
        "kind": Kind.DOCUMENT,
    }
    return render(request, "brain/document.html", context)


@require_safe
def document_file(request, pk):
    document = get_object_or_404(Document.objects.alive(), pk=pk)
    try:
        file = default_storage.open(document.file)
    except FileNotFoundError:
        raise Http404("Không còn file gốc") from None
    record(AuditEvent.Action.EXPORT, f"Tải file gốc {document.name}", obj=document)
    # Luôn tải về, không mở ngay trên trang, để file lạ không chạy trong EveSystem.
    return FileResponse(
        file,
        as_attachment=True,
        filename=document.name,
        content_type="application/octet-stream",
    )


TRASHABLE = {Kind.PAGE: Page, Kind.DOCUMENT: Document}


def _kept(model, user):
    return Page.every.seen_by(user) if model is Page else model.objects


def _locked_row(user, kind, pk, rows):
    """Trang hoặc tài liệu theo loại ghi trên địa chỉ. rows: tên hàm lọc, alive hoặc trash."""
    model = TRASHABLE.get(kind)
    if model is None:
        raise Http404
    try:
        pk = model._meta.pk.to_python(pk)
    except ValidationError:
        raise Http404 from None
    return get_object_or_404(getattr(_kept(model, user), rows)().select_for_update(), pk=pk)


@never_cache
@require_safe
def trash(request):
    rows = [
        (kind, row, row.deleted_at + KEEP_DELETED)
        for kind, model in TRASHABLE.items()
        for row in _kept(model, request.user).trash()
    ]
    rows.sort(key=lambda item: item[2], reverse=True)
    return render(request, "brain/trash.html", {"rows": rows})


@require_POST
def remove(request, kind, pk):
    with transaction.atomic():
        row = _locked_row(request.user, kind, pk, "alive")
        row.deleted_at = timezone.now()
        row.save()
    messages.success(request, f"Đã xoá {row}. Lấy lại được trong 30 ngày, ở mục Đã xoá.")
    return redirect("second-brain")


@require_POST
def bring_back(request, kind, pk):
    try:
        with transaction.atomic():
            row = _locked_row(request.user, kind, pk, "trash")
            row.deleted_at = None
            row.save()
    except IntegrityError:
        messages.error(request, f"Đã có {row} khác đang dùng. Đổi tên hoặc xoá cái đó trước.")
        return redirect("sb-da-xoa")
    messages.success(request, f"Đã lấy lại {row}")
    return redirect(row)


@never_cache
@require_http_methods(["GET", "POST"])
def export_view(request):
    form = ProofForm(request, request.user)
    if form.is_valid() and prove(form, "xuất Second Brain"):
        record(AuditEvent.Action.EXPORT, "Second Brain, Markdown, tất cả các trang")
        name = f"second-brain-{timezone.localdate():%Y-%m-%d}.zip"
        return FileResponse(export.build(), as_attachment=True, filename=name)
    return render(request, "brain/export.html", {"form": form})
