from datetime import timedelta

from django.contrib import messages
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import cache_control, never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.params import choice_param, date_param, id_param, query_without_page, text_param
from inventory.models import Device, Site

from . import photos
from .forms import EditForm, NoteForm, QuickForm
from .models import Photo, Task

PER_PAGE = 50
STATES = [
    ("chua-lam", "Chưa làm"),
    ("dang-lam", "Đang làm"),
    ("qua-han", "Quá hạn"),
    ("da-chot", "Đã chốt"),
]
PERIODS = [
    ("thang", "Tháng này"),
    ("quy", "Quý này"),
    ("nam", "Năm nay"),
    ("tu-chon", "Tự chọn"),
]


def period_range(period, today):
    """Ngày đầu, ngày cuối của tháng, quý, năm có chứa today."""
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
    tasks = _rows().search(text).state(chosen["trang_thai"])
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
    return render(
        request,
        "work/task_list.html",
        {
            "page": Paginator(tasks.order_by("-day", "-id"), PER_PAGE).get_page(
                request.GET.get("trang")
            ),
            "devices": Device.objects.all(),
            "sites": Site.objects.all(),
            "kinds": Task.Kind.choices,
            "states": STATES,
            "periods": PERIODS,
            "text": text,
            "chosen": chosen,
            "start": start,
            "end": end,
            "backwards": bool(start and end and start > end),
            "filtering": bool(text) or any(v not in ("", None) for v in chosen.values()),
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
        tasks = _rows().search(text).order_by("-day", "-id")
        context |= {
            "devices": devices[:10],
            "device_count": devices.count(),
            "tasks": tasks[:20],
            "task_count": tasks.count(),
        }
    return render(request, "work/search.html", context)


def _finish(request, target):
    """Biểu mẫu gửi bằng HTMX cần tiêu đề riêng mới chuyển sang trang khác."""
    if request.headers.get("HX-Request"):
        return HttpResponse(headers={"HX-Redirect": target})
    return redirect(target)


@never_cache
@require_http_methods(["GET", "POST"])
def quick(request):
    device = Device.objects.filter(pk=id_param(request, "thiet-bi"), is_active=True).first()
    form = QuickForm(
        request.POST or None,
        instance=Task(assignee=request.user),
        initial={"device": str(device.pk)} if device else None,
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
                photos.store(task, cleaned)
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
            "max_photos": photos.MAX_PER_SEND,
        },
    )


@never_cache
@require_http_methods(["GET", "POST"])
def task_detail(request, pk):
    task = get_object_or_404(Task.objects.select_related("device", "site", "assignee"), pk=pk)
    if task.is_closed:
        return _closed_task(request, task)
    with transaction.atomic():
        # Khoá dòng để hai tab không vừa sửa vừa chốt cùng một việc.
        task = Task.objects.select_for_update().get(pk=pk)
        if task.is_closed:
            messages.error(request, "Việc này vừa được chốt, nội dung vừa nhập chưa được lưu")
            return redirect(task)
        form = EditForm(request.POST or None, instance=task)
        if request.method == "POST" and form.is_valid():
            task = form.save()
            if "chot" in request.POST:
                task.close()
                messages.success(request, "Đã chốt việc. Từ giờ chỉ ghi bổ sung được.")
                return redirect(task)
            messages.success(request, "Đã lưu, việc này còn làm tiếp")
            return redirect("viec-danh-sach")
    # Biểu mẫu sai đã gán giá trị mới vào task, đọc lại để tiêu đề trang vẫn đúng dữ liệu đang lưu.
    task.refresh_from_db()
    return render(request, "work/task_open.html", {"task": task, "form": form, **_photos(task)})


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
        {"task": task, "form": form, "notes": notes, **_photos(task)},
    )


def _photos(task, error=""):
    items = list(task.photos.all())
    return {
        "photos": items,
        "photo_error": error,
        "max_photos": min(photos.MAX_PER_SEND, photos.MAX_PER_TASK - len(items)),
    }


@never_cache
@require_POST
def photo_add(request, pk):
    error = ""
    uploads = request.FILES.getlist("photos")
    with transaction.atomic():
        task = get_object_or_404(Task.objects.select_for_update(), pk=pk)
        try:
            if not uploads:
                raise photos.PhotoProblem("Chọn ít nhất một ảnh")
            photos.store(task, photos.clean_all(uploads, task.photos.count()))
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
        if task.is_closed:
            messages.error(request, "Việc đã chốt nên không xoá ảnh được")
            return redirect(task)
        photos.remove(photo)
    if request.headers.get("HX-Request"):
        return render(request, "work/photos.html", {"task": task, **_photos(task)})
    messages.success(request, "Đã xoá ảnh")
    return redirect(task)


@cache_control(private=True, max_age=3600)
@require_safe
def photo_file(request, pk):
    photo = get_object_or_404(Photo, pk=pk)
    try:
        file = default_storage.open(photo.file)
    except FileNotFoundError:
        raise Http404("Không còn file ảnh") from None
    return FileResponse(file, content_type="image/jpeg")
