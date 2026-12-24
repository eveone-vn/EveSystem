"""Dừng khẩn cấp: thu hồi mọi quyền, bảo mọi lần chạy dừng, ngưng lịch tới khi có người bật lại."""

from django.db import transaction
from django.utils import timezone

from audit.log import record
from audit.models import AuditEvent
from rollback.models import Rollback

from . import grants
from .models import Brake, Grant, Run


@transaction.atomic
def pull(user):
    now, brake = timezone.now(), Brake.load()
    brake.pulled_at, brake.pulled_by = now, user
    brake.save()
    ended = grants.end(Grant.objects.all(), "Dừng khẩn cấp", now)
    stopped = Run.objects.live().update(stop_asked=True)
    stopped += Rollback.objects.live().update(stop_asked=True)
    text = f"Dừng khẩn cấp: thu hồi {ended} quyền, dừng {stopped} lần chạy, ngưng lịch chạy"
    record(AuditEvent.Action.RUN, text, obj=brake, actor=user)


def release(user):
    Brake.objects.filter(pk=1).update(pulled_at=None)
    record(AuditEvent.Action.RUN, "Bật lại lịch chạy sau khi dừng khẩn cấp", actor=user)
