import logging
from datetime import timedelta

from axes.signals import user_locked_out
from django.contrib.auth import get_user_model
from django.db import transaction
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from delivery import outbox

from .models import Message
from .words import link

log = logging.getLogger("eve.alerts")
# Có người dò mật khẩu liên tục thì không để họ làm hết hạn mức tin Zalo.
MAX_PER_HOUR = 5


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
            subject = "KHẨN CẤP: tài khoản EveSystem bị tạm khoá 15 phút"
            lines = [
                subject,
                f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
                "Nhập sai mật khẩu hoặc mã MFA 5 lần liên tiếp.",
                "Không phải mình thì xem ai đang thử, đổi mật khẩu.",
            ]
            if recent == MAX_PER_HOUR - 1:
                lines.append("Đang có nhiều lần khoá, trong 1 giờ tới EveSystem không gửi thêm.")
            path = f"{reverse('cai-dat')}?hanh-dong=locked#nhat-ky"
            text = "\n".join([*lines, f"Xem: {link(path)}"])
            message = Message.objects.create(
                kind=Message.Kind.SECURITY, due_at=now, released_at=now, subject=subject, text=text
            )
            outbox.queue(subject, text, message)
    except Exception:
        # Không gửi được tin thì vẫn phải trả lời trang đăng nhập như thường.
        log.exception("Chưa xếp được tin báo khoá tài khoản")
