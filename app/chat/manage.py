"""Cột danh sách, thư mục, file gửi kèm, chọn ghi chú, xuất file của Trò chuyện."""

from django import forms
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from brain import index
from brain.models import Kind
from core.forms import NfcMixin
from core.params import id_param, text_param

from . import actions, files, listing
from .models import KEEP_DELETED, Attachment, Chat, Folder

MOST_NOTES = 30


class NameForm(NfcMixin, forms.Form):
    name = forms.CharField(
        max_length=100,
        error_messages={"required": "Nhập tên", "max_length": "Dài quá 100 chữ"},
    )

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].replace("\0", "").split())


def _panel(request, **more):
    """Vẽ lại cột danh sách đúng chỗ đang xem. Trang gửi kèm chỗ đó trong từng biểu mẫu."""
    sent = request.POST if request.method == "POST" else request.GET
    context = listing.panel(
        request.user,
        text=" ".join(sent.get("tim", "")[:100].replace("\0", "").split()),
        place=sent.get("thu-muc", "")[:19],
        archived=sent.get("luu-tru") == "1",
    )
    opened = sent.get("dang-mo", "")
    mine = Chat.objects.filter(user=request.user)
    chat = mine.filter(pk=opened).first() if opened.isdecimal() and len(opened) < 19 else None
    return render(request, "chat/list.html", context | {"chat": chat} | more)


@never_cache
@require_safe
def panel(request):
    return _panel(request)


def _go(target):
    return HttpResponse(headers={"HX-Redirect": target})


def _rename(request, chat):
    form = NameForm(request.POST)
    if not form.is_valid():
        return form.errors["name"][0]
    chat.title = form.cleaned_data["name"]
    chat.save(update_fields=["title"])


def _move(request, chat):
    pk = request.POST.get("vao", "")
    if name := request.POST.get("name", "").strip():
        folder = _add_folder(request.user, name)
        if folder is None:
            return "Tên thư mục dài quá 100 chữ"
    elif pk:
        folder = get_object_or_404(Folder, pk=pk if pk.isdecimal() else 0, user=request.user)
    else:
        folder = None
    chat.folder = folder
    chat.save(update_fields=["folder"])


def _set(**values):
    def change(request, chat):
        Chat.objects.filter(pk=chat.pk).update(**{k: v() for k, v in values.items()})

    return change


def _archive(request, chat):
    actions.stop(chat)
    Chat.objects.filter(pk=chat.pk).update(archived_at=timezone.now())


def _remove(request, chat):
    actions.throw_away(chat, request.user)


# Việc làm được với một cuộc: (hàm, đang mở cuộc đó thì tải lại trang hay về trang trống).
CHOICES = {
    "ghim": (_set(is_pinned=lambda: True), "reload"),
    "bo-ghim": (_set(is_pinned=lambda: False), "reload"),
    "doi-ten": (_rename, "reload"),
    "chuyen": (_move, "reload"),
    "chua-doc": (_set(is_unread=lambda: True), "home"),
    "da-doc": (_set(is_unread=lambda: False), ""),
    "luu-tru": (_archive, "home"),
    "tra-lai": (_set(archived_at=lambda: None), "reload"),
    "xoa": (_remove, "home"),
}


@never_cache
@require_safe
def row_menu(request, pk):
    """Thao tác của một dòng, chỉ tải khi bấm nút ba chấm."""
    chat = get_object_or_404(Chat, pk=pk, user=request.user)
    folders = listing.places(request.user)["folders"]
    context = {"chat": chat, "folders": folders, "keep": KEEP_DELETED.days}
    return render(request, "chat/row_menu.html", context)


@require_POST
def change(request, pk, choice):
    chat = get_object_or_404(Chat, pk=pk, user=request.user)
    if choice not in CHOICES:
        raise Http404
    act, after = CHOICES[choice]
    problem = act(request, chat)
    is_here = request.POST.get("dang-mo") == str(pk)
    home = reverse("tro-chuyen")
    if not request.headers.get("HX-Request"):
        return redirect(home if after == "home" else chat)
    if is_here and after and not problem:
        return _go(home if after == "home" else chat.get_absolute_url())
    said = "Đã xoá khỏi danh sách" if choice == "xoa" else ""
    return _panel(request, problem=problem, said=said)


def _add_folder(user, name):
    form = NameForm({"name": name})
    if not form.is_valid():
        return None
    return Folder.objects.create(user=user, name=form.cleaned_data["name"])


@require_POST
def folder_add(request):
    folder = _add_folder(request.user, request.POST.get("name", ""))
    if folder is None:
        return _panel(request, problem="Nhập tên thư mục, dài nhất 100 chữ")
    return _go(f"{reverse('tro-chuyen')}?thu-muc={folder.pk}")


@require_POST
def folder_change(request, pk, choice):
    """Đổi tên, bỏ thư mục. Bỏ thư mục thì các cuộc bên trong vẫn còn."""
    folder = get_object_or_404(Folder, pk=pk, user=request.user)
    if choice == "xoa":
        folder.delete()
        return _go(reverse("tro-chuyen"))
    if choice != "doi-ten":
        raise Http404
    problem = _rename_folder(request, folder)
    return _panel(request, problem=problem)


def _rename_folder(request, folder):
    form = NameForm(request.POST)
    if not form.is_valid():
        return form.errors["name"][0]
    folder.name = form.cleaned_data["name"]
    folder.save()


@never_cache
@require_safe
def export(request, pk):
    chat = get_object_or_404(Chat, pk=pk, user=request.user)
    record(AuditEvent.Action.EXPORT, f"Trò chuyện số {chat.pk}, file Markdown")
    response = HttpResponse(listing.as_markdown(chat), content_type="text/markdown; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{listing.file_name(chat)}"'
    return response


# File gửi kèm


@require_POST
def file_add(request):
    """Đọc file rồi hiện bản đã che. Người gửi bấm Đính kèm thì file mới vào câu hỏi."""
    upload, context = request.FILES.get("file"), {}
    chat = Chat.objects.filter(pk=id_param(request, "cuoc"), user=request.user).first()
    try:
        if upload is None:
            raise files.Problem("Chọn một file")
        file = files.take(request.user, upload)
        masked = files.cover(file, chat)
        context = {"file": file, "masked": masked, "most": files.MOST_LETTERS}
    except files.Problem as problem:
        context = {"problem": str(problem)}
    return render(request, "chat/file.html", context)


@require_POST
def file_use(request, pk):
    file = get_object_or_404(Attachment, pk=pk, user=request.user, turn=None)
    if files.cover(file).blocked:
        raise Http404
    file.is_seen = True
    file.save(update_fields=["is_seen"])
    return render(request, "chat/file_chip.html", {"file": file})


@require_POST
def file_drop(request, pk):
    get_object_or_404(Attachment, pk=pk, user=request.user, turn=None).delete()
    return HttpResponse()


# Chọn ghi chú để hỏi


@never_cache
@require_http_methods(["GET"])
def notes(request):
    """Trang trong Second Brain khớp chữ đang gõ, để hỏi về trang đó."""
    text = text_param(request, "tim")
    kinds = None if text else (Kind.PAGE, Kind.DOCUMENT)
    found, _ = index.search(text, kinds, user=request.user)
    return render(request, "chat/notes.html", {"entries": found[:MOST_NOTES], "text": text})
