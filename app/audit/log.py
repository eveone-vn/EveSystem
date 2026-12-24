"""Ghi nhật ký kiểm toán: ai, lúc nào, làm gì, từ địa chỉ nào."""

from contextvars import ContextVar

from core.net import client_ip

from .models import AuditEvent

current_request = ContextVar("eve_audit_request", default=None)

SYSTEM = "Hệ thống"


def record(action, summary, *, obj=None, changes=None, actor=None, request=None, ip=None):
    request = request or current_request.get()
    if actor is None and request is not None:
        user = getattr(request, "user", None)
        actor = user if user is not None and user.is_authenticated else None
    # Người chưa đăng nhập không có tên. Việc chạy nền, lệnh trên VM ghi là Hệ thống.
    name = actor.get_username() if actor else ("Chưa đăng nhập" if request else SYSTEM)
    return AuditEvent.objects.create(
        action=action,
        summary=summary[:255],
        actor_id=actor.pk if actor else None,
        actor_name=name,
        object_type=str(obj._meta.verbose_name) if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        changes=changes or {},
        ip=client_ip(request) if request else ip,
    )
