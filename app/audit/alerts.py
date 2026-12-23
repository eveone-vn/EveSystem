"""Cảnh báo có người thử đăng nhập, hiện trên trang Hôm nay. Gửi ra Zalo, Telegram làm ở v0.1.1."""

from django.db.models import Count, Q

from .models import AuditEvent

Action = AuditEvent.Action
# Gõ nhầm vài lần là chuyện thường ngày, không cần báo.
FAILURES = 5


def login_alert(user):
    """Số lần đăng nhập sai, bị khoá kể từ lần đăng nhập trước của người này."""
    logins = AuditEvent.objects.filter(action=Action.LOGIN, actor=user).order_by("-id")
    before = logins.values_list("id", flat=True)[1:2]
    counts = AuditEvent.objects.filter(
        id__gt=before[0] if before else 0, action__in=(Action.LOGIN_FAILED, Action.LOCKED)
    ).aggregate(
        failed=Count("id", filter=Q(action=Action.LOGIN_FAILED)),
        locked=Count("id", filter=Q(action=Action.LOCKED)),
    )
    return counts if counts["locked"] or counts["failed"] >= FAILURES else None
