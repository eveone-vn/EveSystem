import logging

from django.contrib.auth.decorators import login_not_required
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .jobs import worker_alive

log = logging.getLogger("eve")


def database_ok():
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except DatabaseError:
        log.exception("Không kết nối được cơ sở dữ liệu")
        return False


@never_cache
@require_safe
def home(request):
    """Trang chủ. Phần 6 sẽ đưa việc hôm nay, quá hạn, sắp hết hạn vào đây."""
    db = database_ok()
    try:
        worker = db and worker_alive()
    except DatabaseError:
        worker = False
    checks = [
        ("Ứng dụng web", True, ""),
        ("Cơ sở dữ liệu", db, "Xem nhật ký container postgres"),
        ("Bộ chạy nền", worker, "Chờ khoảng 1 phút rồi tải lại trang"),
    ]
    return render(request, "home.html", {"checks": checks, "all_ok": all(c[1] for c in checks)})


@require_safe
def more(request):
    """Mục Thêm trên điện thoại: những trang không đủ chỗ ở thanh dưới."""
    return render(request, "more.html")


@login_not_required
@never_cache
@require_safe
def healthz(request):
    """Docker gọi địa chỉ này. Caddy chặn từ bên ngoài."""
    ok = database_ok()
    return JsonResponse({"ok": ok}, status=200 if ok else 503)
