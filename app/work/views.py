from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.params import (
    choice_param,
    date_param,
    id_param,
    query_without,
    query_without_page,
    text_param,
)
from inventory.models import Device, Site
from ipam.models import IpAddress
from plans.models import Procedure

from . import finder, photos
from .forms import CancelForm, EditForm, NoteForm, QuickForm
from .models import Photo, StepsLeft, Task, TaskStep

PER_PAGE = 50
STATES = [
    ("chua-lam", "Chưa làm"),
    ("dang-lam", "Đang làm"),
    ("qua-han", "Quá hạn"),
    ("da-chot", "Đã chốt"),
    ("da-huy", "Đã huỷ"),
]
PERIODS = [
    ("thang", "Tháng này"),
    ("quy", "Quý này"),
    ("nam", "Năm nay"),
    ("tu-chon", "Tự chọn"),
]


def period_range(period, today):
    """Ngày đầu, ngày cuối của ngày, tuần, tháng, quý, năm có chứa today."""
    if period in ("ngay", "tuan"):
        start = today - timedelta(days=today.weekday() if period == "tuan" else 0)
        return start, start + timedelta(days=6 if period == "tuan" else 0)
    first_month, months = {
        "thang": (today.month, 1),
        "quy": ((today.month - 1) // 3 * 3 + 1, 3),
        "nam": (1, 12),
    }[period]
    start = today.replace(month=first_month, day=1)
    after = first_month + months
    end = start.replace(year=start.year + (after > 12), month=(after - 1) % 12 + 1)
    return start, end - timedelta(days=1)


def _rows():
    return Task.objects.with_day().select_related("device", "site")


@never_cache
@require_safe
def task_list(request):
    text = text_param(request, "tim")
    chosen = {
        "loai": choice_param(request, "loai", Task.Kind.values),
        "thiet_bi": id_param(request, "thiet-bi"),
        "dia_diem": id_param(request, "dia-diem"),
        "trang_thai": choice_param(request, "trang-thai", dict(STATES)),
        "thoi_gian": choice_param(request, "thoi-gian", dict(PERIODS)),
    }
    tasks = _rows().search(text)
    if chosen["loai"]:
        tasks = tasks.filter(kind=chosen["loai"])
    if chosen["thiet_bi"] is not None:
        tasks = tasks.filter(device=chosen["thiet_bi"])
    if chosen["dia_diem"] is not None:
        tasks = tasks.filter(site=chosen["dia_diem"])
    start = end = None
    if chosen["thoi_gian"] == "tu-chon":
        start, end = date_param(request, "tu"), date_param(request, "den")
    elif chosen["thoi_gian"]:
        start, end = period_range(chosen["thoi_gian"], timezone.localdate())
    if start:
        tasks = tasks.filter(day__gte=start)
    if end:
        tasks = tasks.filter(day__lte=end)
    states = [(key, label, tasks.state(key).count()) for key, label in STATES]
    total = tasks.kept().count()
    tasks = tasks.state(chosen["trang_thai"])
    if chosen["trang_thai"] != "da-huy":
        tasks = tasks.kept()
    filter_count = sum(value not in ("", None) for value in chosen.values())
    return render(
        request,
        "work/task_list.html",
        {
            "total": total,
            "state_query": query_without(request, "trang", "trang-thai"),
            "page": Paginator(tasks.order_by("-day", "-id"), PER_PAGE).get_page(
                request.GET.get("trang")
            ),
            "devices": Device.objects.all(),
            "sites": Site.objects.all(),
            "kinds": Task.Kind.choices,
            "states": states,
            "periods": PERIODS,
            "text": text,
            "chosen": chosen,
            "start": start,
            "end": end,
            "backwards": bool(start and end and start > end),
            "filtering": bool(text) or filter_count > 0,
            "filter_count": filter_count,
            "query": query_without_page(request),
        },
    )


@never_cache
@require_safe
def search(request):
    """Ô tìm ở đầu mọi trang: tìm cả thiết bị lẫn việc."""
    text = text_param(request, "tim")
    context = {"text": text}
    if text:
        devices = Device.objects.select_related("site").search(text)
        tasks = _rows().kept().search(text).order_by("-day", "-id")
        context |= {
            "devices": devices[:10],
            "device_count": devices.count(),
            "addresses": IpAddress.objects.filter(is_mgmt=False)
            .select_related("subnet__site", "device")
            .search(text)[:10],
            "tasks": tasks[:20],
            "task_count": tasks.count(),
        }
    return render(request, "work/search.html", context)


@never_cache
@require_safe
def quick_find(request):
    """Danh sách hiện ngay dưới ô tìm khi đang gõ, mở bằng Ctrl + K."""
    text = text_param(request, "tim")
    return render(
        request, "work/find.html", {"text": text, "groups": finder.find(text, request.user)}
    )


def _finish(request, target):
    """Biểu mẫu gửi bằng HTMX cần tiêu đề riêng mới chuyển sang trang khác."""
    if request.headers.get("HX-Request"):
        return HttpResponse(headers={"HX-Redirect": target})
    return redirect(target)


@never_cache
@require_http_methods(["GET", "POST"])
def quick(request):
    device = Device.objects.filter(pk=id_param(request, "thiet-bi"), is_active=True).first()
    procedure = Procedure.objects.filter(pk=id_param(request, "quy-trinh"), is_active=True).first()
    initial = {"device": str(device.pk)} if device else {}
    if procedure:
        initial |= {"kind": procedure.kind, "title": procedure.name}
    elif "nhap" in request.GET and (draft := request.session.get("viec-nhap")):
        # Từ nút Tạo việc trong trò chuyện, việc này chưa làm.
        initial |= {"title": draft, "done": False}
    form = QuickForm(
        request.POST or None,
        instance=Task(assignee=request.user, giver=request.user),
        by=request.user,
        initial=initial,
        version=procedure.current if procedure else None,
    )
    photo_error = ""
    if request.method == "POST":
        valid = form.is_valid()
        try:
            cleaned = photos.clean_all(request.FILES.getlist("photos")) if valid else []
        except photos.PhotoProblem as problem:
            photo_error, valid = str(problem), False
        if valid:
            with transaction.atomic():
                task = form.save()
                photos.store(task.photos, cleaned)
            if procedure:
                messages.success(request, f"Đã tạo việc từ quy trình {procedure.name}")
                return _finish(request, task.get_absolute_url())
            done = "Đã lưu vào sổ việc" if task.is_closed else "Đã lưu, việc này còn làm tiếp"
            messages.success(request, f"{done}: {task.title}")
            if device:
                return _finish(request, device.get_absolute_url())
            return _finish(request, reverse("viec-danh-sach"))
    page = "work/quick_fields.html" if request.headers.get("HX-Request") else "work/quick.html"
    return render(
        request,
        page,
        {
            "form": form,
            "photo_error": photo_error,
            "device": device,
            "procedure": procedure,
            "max_photos": photos.MAX_PER_SEND,
        },
    )


def _can_edit(request, task):
    """Việc của người khác thì chỉ xem được, trừ người có toàn quyền ở Công việc."""
    return request.access.owns("cv", task.site_id, task.assignee, task.giver)


def _check_edit(request, task):
    if not _can_edit(request, task):
        raise PermissionDenied


@never_cache
@require_http_methods(["GET", "POST"])
def task_detail(request, pk):
    task = get_object_or_404(
        Task.objects.select_related("device", "site", "assignee", "giver", "closed_by"), pk=pk
    )
    if task.is_closed:
        return _closed_task(request, task)
    with transaction.atomic():
        # Khoá dòng để hai tab không vừa sửa vừa chốt cùng một việc.
        task = Task.objects.select_for_update().get(pk=pk)
        if task.is_closed:
            messages.error(request, "Việc này vừa được chốt, nội dung vừa nhập chưa được lưu")
            return redirect(task)
        if not _can_edit(request, task):
            if request.method == "POST":
                raise PermissionDenied
            context = {"task": task, "view_only": True, **_photos(task), **_steps(task)}
            return render(request, "work/task_closed.html", context)
        form = EditForm(request.POST or None, instance=task, by=request.user)
        if request.method == "POST" and form.is_valid():
            task = form.save()
            if "chot" in request.POST:
                try:
                    task.close(request.user)
                except StepsLeft as problem:
                    # Phần vừa nhập vẫn được lưu, chỉ việc chốt là chưa làm.
                    messages.error(request, str(problem))
                else:
                    messages.success(request, "Đã chốt việc. Từ giờ chỉ ghi bổ sung được.")
                return redirect(task)
            messages.success(request, "Đã lưu, việc này còn làm tiếp")
            return redirect("viec-danh-sach")
    # Biểu mẫu sai đã gán giá trị mới vào task, đọc lại để tiêu đề trang vẫn đúng dữ liệu đang lưu.
    task.refresh_from_db()
    return render(
        request,
        "work/task_open.html",
        {
            "task": task,
            "form": form,
            "cancel": CancelForm(),
            **_photos(task),
            **_steps(task),
        },
    )


@require_POST
def task_cancel(request, pk):
    """Không xoá việc, chỉ ghi lý do rồi khoá lại, để về sau vẫn biết vì sao không làm."""
    form = CancelForm(request.POST)
    with transaction.atomic():
        task = get_object_or_404(Task.objects.select_for_update(), pk=pk)
        _check_edit(request, task)
        if task.is_closed:
            messages.error(request, "Việc này đã được chốt hoặc huỷ trước đó")
        elif form.is_valid():
            task.cancel(form.cleaned_data["reason"], request.user)
            messages.success(request, "Đã huỷ việc này, không tính vào báo cáo")
        else:
            messages.error(request, f"Chưa huỷ được. {form.errors['reason'][0]}")
    return redirect(task)


def _closed_task(request, task):
    form = NoteForm(request.POST if "text" in request.POST else None)
    if request.method == "POST":
        if "text" not in request.POST:
            # Tab cũ gửi biểu mẫu sửa sau khi việc đã chốt ở tab khác.
            messages.error(request, "Việc đã chốt nên không sửa được, chỉ ghi bổ sung")
            return redirect(task)
        if form.is_valid():
            form.instance.task = task
            form.instance.author = request.user
            form.save()
            messages.success(request, "Đã ghi bổ sung")
            return redirect(task)
    notes = task.notes.select_related("author")
    return render(
        request,
        "work/task_closed.html",
        {"task": task, "form": form, "notes": notes, **_photos(task), **_steps(task)},
    )


def _steps(task):
    steps = list(task.steps.all())
    done = sum(step.done_at is not None for step in steps)
    return {"steps": steps, "done_count": done, "left_count": len(steps) - done}


@require_POST
def step_set(request, pk):
    step = get_object_or_404(TaskStep, pk=pk)
    with transaction.atomic():
        # Khoá việc trước, để không đánh dấu bước đúng lúc việc đang được chốt.
        task = Task.objects.select_for_update().get(pk=step.task_id)
        _check_edit(request, task)
        if task.is_closed:
            messages.error(request, "Việc đã chốt nên không sửa được các bước")
            return _finish(request, task.get_absolute_url())
        step.refresh_from_db()
        done = request.POST.get("xong") == "1"
        if done != (step.done_at is not None):
            step.done_at = timezone.now() if done else None
            step.save()
        if done and not task.is_started:
            task.is_started = True
            task.save()
    if request.headers.get("HX-Request"):
        return render(request, "work/steps.html", {"task": task, **_steps(task)})
    return redirect(task)


def _photos(task, error=""):
    items = list(task.photos.all())
    return {
        "photos": items,
        "photo_error": error,
        "max_photos": min(photos.MAX_PER_SEND, photos.MAX_PER_RECORD - len(items)),
    }


@never_cache
@require_POST
def photo_add(request, pk):
    error = ""
    uploads = request.FILES.getlist("photos")
    with transaction.atomic():
        task = get_object_or_404(Task.objects.select_for_update(), pk=pk)
        _check_edit(request, task)
        try:
            if not uploads:
                raise photos.PhotoProblem("Chọn ít nhất một ảnh")
            photos.store(task.photos, photos.clean_all(uploads, task.photos.count()))
        except photos.PhotoProblem as problem:
            error = str(problem)
    if request.headers.get("HX-Request"):
        return render(request, "work/photos.html", {"task": task, **_photos(task, error)})
    if error:
        messages.error(request, error)
    return redirect(task)


@require_POST
def photo_delete(request, pk):
    with transaction.atomic():
        photo = get_object_or_404(Photo.objects.select_related("task"), pk=pk)
        task = Task.objects.select_for_update().get(pk=photo.task_id)
        _check_edit(request, task)
        if task.is_closed:
            messages.error(request, "Việc đã chốt nên không xoá ảnh được")
            return redirect(task)
        photos.remove(photo)
    if request.headers.get("HX-Request"):
        return render(request, "work/photos.html", {"task": task, **_photos(task)})
    messages.success(request, "Đã xoá ảnh")
    return redirect(task)


@never_cache
@require_safe
def photo_file(request, pk, model=Photo):
    photo = get_object_or_404(model, pk=pk)
    try:
        file = default_storage.open(photo.file)
    except FileNotFoundError:
        raise Http404("Không còn file ảnh") from None
    return FileResponse(file, content_type="image/jpeg")
