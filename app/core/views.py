import logging
from dataclasses import asdict

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.db import DatabaseError, connection
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.forms import LookForm
from alerts.models import Incident
from audit.alerts import login_alert
from audit.log import record
from audit.models import AuditEvent
from delivery.models import DeliverySettings
from eve import RELEASED, VERSION
from expiry.items import due_soon, for_home
from reports.mail import due_report
from stock.models import Item
from work.models import Task

from . import backup, look, notices
from .jobs import worker_alive
from .stats import stat

log = logging.getLogger("eve")

# Số dòng tối đa của mỗi phần ở trang Hôm nay, còn nữa thì có liên kết xem tất cả.
LOW_SHOWN = 6
SHOWN = 10


def database_ok():
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except DatabaseError:
        log.exception("Không kết nối được cơ sở dữ liệu")
        return False


def _tasks_with_steps():
    return Task.objects.select_related("device", "site").annotate(
        steps_all=Count("steps"),
        steps_done=Count("steps", filter=Q(steps__done_at__isnull=False)),
    )


@never_cache
@require_safe
def home(request):
    """Trang chủ trả lời: việc nào quá hạn, hôm nay làm gì, mục nào sắp hết hạn."""
    today = timezone.localdate()
    late = Task.objects.state("qua-han", today)
    late_rows = list(_tasks_with_steps().state("qua-han", today).order_by("due_on", "id")[:SHOWN])
    for task in late_rows:
        task.late = (today - task.due_on).days
    due = _tasks_with_steps().filter(closed_at=None, due_on=today).order_by("-is_started", "id")
    expiring = due_soon(today)
    coming, past = for_home(expiring, SHOWN)
    late_count, done = late.count(), Task.objects.state("da-chot").filter(worked_on=today).count()
    soon, over = (sum(item.left >= 0 for item in expiring), sum(item.left < 0 for item in expiring))
    due = list(due)
    incidents = list(Incident.objects.open().urgent_first())
    todo = reverse("viec-danh-sach")
    context = {
        "stats": [
            stat(
                "incident",
                "Sự cố đang mở",
                len(incidents),
                incidents[0].title if incidents else "mọi thứ đang chạy tốt",
                "ok" if not incidents else "danger" if incidents[0].is_critical else "warning",
                reverse("su-co"),
            ),
            stat(
                "work",
                "Việc quá hạn",
                late_count,
                "làm trước" if late_count else "không có việc trễ",
                "danger" if late_count else "ok",
                f"{todo}?trang-thai=qua-han",
            ),
            stat("today", "Tới hạn hôm nay", len(due), f"đã xong {done} việc", url=todo),
            stat(
                "expiry",
                "Sắp hết hạn",
                soon,
                f"{over} mục đã quá hạn" if over else "trong 60 ngày tới",
                "danger" if over else "warning" if soon else "ok",
                reverse("het-han"),
            ),
        ],
        "today": today,
        "report_due": DeliverySettings.load().report_to and due_report(today),
        "worker": worker_alive(),
        "login_alert": login_alert(request.user),
        "late": late_rows,
        "late_count": late_count,
        "due": due,
        "done_count": done,
        "backup": backup.status(),
        "low_items": list(Item.objects.low()[:LOW_SHOWN]),
        "coming": coming,
        "coming_count": soon,
        "past": past,
        "past_count": over,
    }
    return render(request, "home.html", context)


@require_safe
def more(request):
    """Mục Thêm trên điện thoại: những trang không đủ chỗ ở thanh dưới."""
    return render(request, "more.html")


@never_cache
@require_safe
def backup_page(request):
    context = {"backup": backup.status(), "trial": backup.last_trial()}
    return render(request, "backup.html", context)


@require_POST
def backup_now(request):
    try:
        backup.request_backup()
    except OSError:
        log.exception("Không gửi được yêu cầu backup")
        messages.error(request, "Chưa gửi được yêu cầu. Xem nhật ký container web.")
    else:
        record(AuditEvent.Action.BACKUP, "Yêu cầu backup ngay")
        messages.success(request, "Đã gửi yêu cầu backup. Tải lại trang sau 1 phút để xem kết quả.")
    return redirect("sao-luu")


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def look_page(request):
    """Trang Hiển thị cùng menu tài khoản: bấm mục nào lưu ngay mục đó, không phải tải lại trang."""
    if request.method != "POST":
        return render(request, "look.html")
    own, choice = look.current(request)
    if "pham_vi" in request.POST:
        own = request.POST["pham_vi"] == look.OWN
    sent = {name: request.POST[name] for name in asdict(choice) if name in request.POST}
    form = LookForm(asdict(choice) | sent)
    quick = "nhanh" in request.POST
    if not form.is_valid():
        if quick:
            wrong = "dark_from" in form.errors and form.errors["dark_from"][0]
            return HttpResponseBadRequest(
                wrong or "Lựa chọn không đúng", content_type="text/plain; charset=utf-8"
            )
        for problem in form.errors.values():
            messages.error(request, problem[0])
        return redirect("giao-dien")
    if quick:
        response = HttpResponse(status=204)
        if form.cleaned_data["background"] == look.BY_HOUR:
            hours = (form.cleaned_data[name] for name in ("light_from", "dark_from"))
            response["X-Eve-Gio"] = "-".join(f"{hour:%H:%M}" for hour in hours)
    else:
        messages.success(
            request,
            "Đã đổi giao diện trên máy này"
            if own
            else "Đã đổi giao diện trên mọi máy của tài khoản",
        )
        response = redirect("giao-dien")
    return look.save(request, response, look.Choice(**form.cleaned_data), own)


@never_cache
@require_safe
def session_check(request):
    """Trang mở lâu gọi địa chỉ này trước khi gửi biểu mẫu.

    Phiên còn thì trả về mã chống giả mạo mới, hết phiên thì bị chuyển sang trang đăng nhập.
    Nhờ vậy nội dung đang gõ không mất theo phiên.
    """
    return JsonResponse({"csrf": get_token(request)})


@login_not_required
@never_cache
@require_safe
def healthz(request):
    """Docker gọi địa chỉ này. Caddy chặn từ bên ngoài."""
    ok = database_ok()
    return JsonResponse({"ok": ok}, status=200 if ok else 503)


@require_safe
def about(request):
    return render(request, "about.html", {"number": VERSION, "released": RELEASED})


@require_safe
def open_source(request):
    return render(request, "open_source.html", {"text": notices.page()})
