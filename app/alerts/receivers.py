import logging
from datetime import timedelta

from axes.signals import user_locked_out
from django.contrib.auth import get_user_model
from django.db import transaction
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from accounts.signals import passkey_added
from configs.signals import config_failed
from delivery import outbox
from vault.signals import host_key_changed, secret_revealed

from .models import Message
from .words import link

log = logging.getLogger("eve.alerts")
# Có người dò mật khẩu liên tục thì không để họ làm hết hạn mức tin Zalo.
MAX_PER_HOUR = 5


def _send(lines, path, now):
    text = "\n".join([*lines, f"Xem: {link(path)}"])
    message = Message.objects.create(
        kind=Message.Kind.SECURITY, due_at=now, released_at=now, subject=lines[0], text=text
    )
    outbox.queue(lines[0], text, message)


@receiver(user_locked_out)
def on_locked_out(username, **_):
    """Mỗi lần khoá một tin. Tin không có tên tài khoản, địa chỉ IP."""
    if not get_user_model().objects.filter(username=username or "").exists():
        return
    now = timezone.now()
    try:
        with transaction.atomic():
            recent = Message.objects.filter(
                kind=Message.Kind.SECURITY, released_at__gt=now - timedelta(hours=1)
            ).count()
            if recent >= MAX_PER_HOUR:
                return
            lines = [
                "KHẨN CẤP: tài khoản EveSystem bị tạm khoá 15 phút",
                f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
                "Nhập sai mật khẩu hoặc mã MFA 5 lần liên tiếp.",
                "Không phải mình thì xem ai đang thử, đổi mật khẩu.",
            ]
            if recent == MAX_PER_HOUR - 1:
                lines.append("Đang có nhiều lần khoá, trong 1 giờ tới EveSystem không gửi thêm.")
            _send(lines, f"{reverse('cai-dat')}?hanh-dong=locked#nhat-ky", now)
    except Exception:
        # Không gửi được tin thì vẫn phải trả lời trang đăng nhập như thường.
        log.exception("Chưa xếp được tin báo khoá tài khoản")


@receiver(passkey_added)
def on_passkey_added(passkey, **_):
    """Có thêm một máy đăng nhập được thì luôn báo, không tính vào giới hạn mỗi giờ ở trên."""
    now = timezone.now()
    lines = [
        "Bảo mật: có máy mới đăng ký xác minh vào EveSystem",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        f"Máy: {passkey.name}, {passkey.how}",
        "Không phải mình thì gỡ máy đó, đổi mật khẩu ngay.",
    ]
    try:
        with transaction.atomic():
            _send(lines, reverse("xac-minh"), now)
    except Exception:
        log.exception("Chưa xếp được tin báo máy mới đăng ký")


@receiver(secret_revealed)
def on_secret_revealed(what, reason, **_):
    """Mỗi lần xem một tin, không giới hạn. Tin không có mật khẩu, địa chỉ IP."""
    now = timezone.now()
    lines = [
        "Bảo mật: vừa có người xem mật khẩu trong EveSystem",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        f"Đã xem: {what}",
        f"Lý do: {reason}",
        "Không phải mình thì đổi mật khẩu thiết bị, đổi mật khẩu EveSystem ngay.",
    ]
    try:
        with transaction.atomic():
            _send(lines, f"{reverse('cai-dat')}?hanh-dong=reveal#nhat-ky", now)
    except Exception:
        log.exception("Chưa xếp được tin báo xem mật khẩu")


@receiver(host_key_changed)
def on_host_key_changed(device, **_):
    now = timezone.now()
    lines = [
        f"KHẨN CẤP: khoá máy chủ SSH của {device.name} đã đổi",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        "EveSystem đã dừng kết nối, chưa gửi mật khẩu.",
        "Vừa thay thiết bị hoặc cài lại thì xác nhận khoá mới. Không phải thì xem có máy giả mạo.",
    ]
    try:
        with transaction.atomic():
            _send(lines, device.get_absolute_url(), now)
    except Exception:
        log.exception("Chưa xếp được tin báo khoá máy chủ SSH đổi")


@receiver(config_failed)
def on_config_failed(run, **_):
    now, what = timezone.now(), run.get_what_display().lower()
    lines = [
        f"Cảnh báo: chưa đọc được {what} của {run.device.name}",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        f"Lỗi: {run.error}",
        "Đã thử hai lần. Đêm mai EveSystem đọc lại.",
    ]
    try:
        with transaction.atomic():
            _send(lines, run.device.get_absolute_url(), now)
    except Exception:
        log.exception("Chưa xếp được tin báo lỗi đọc cấu hình")
