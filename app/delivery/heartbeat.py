"""Báo cho Healthchecks.io là EveSystem còn chạy. Quá 15 phút không báo thì họ gửi email."""

from datetime import timedelta

from django.utils import timezone

from alerts.models import Incident, Kind
from core.models import JobRun
from monitor.watch import WATCHER

from . import senders
from .models import ChannelState, DeliverySettings
from .senders import SendError

EVERY = timedelta(minutes=5)
RETRY = timedelta(minutes=1)
PATIENCE = timedelta(minutes=2)
SILENT = timedelta(minutes=15)


def problem(setup, now):
    """Lý do EveSystem đang không cảnh báo được, rỗng khi mọi thứ bình thường."""
    if not JobRun.objects.filter(name=WATCHER, last_success_at__gt=now - PATIENCE).exists():
        return "Bộ xét cảnh báo không chạy"
    if Incident.objects.open().filter(kind=Kind.NO_DATA, item="prometheus").exists():
        return "Prometheus không trả lời"
    ready = setup.ready_channels()
    dead = ChannelState.objects.filter(name__in=ready, failing_since__lt=now - SILENT).count()
    if ready and dead == len(ready):
        return "Mọi kênh gửi đều lỗi"
    return ""


def beat(now=None):
    now = now or timezone.now()
    setup = DeliverySettings.load()
    if not setup.secret("ping") or setup.is_ping_paused:
        return
    state, _ = ChannelState.objects.get_or_create(name=ChannelState.PING)
    if state.retry_at and state.retry_at > now:
        return
    error = problem(setup, now)
    if not error:
        try:
            senders.ping(setup)
        except SendError as failed:
            error = str(failed)
    if error:
        state.failing_since = state.failing_since or now
        state.retry_at = now + RETRY
    else:
        state.last_ok_at = now
        state.failing_since = None
        state.retry_at = now + EVERY
    state.last_error = error[:300]
    state.save()
