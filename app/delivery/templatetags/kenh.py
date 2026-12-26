from datetime import timedelta

from django import template
from django.utils import timezone

from accounts.roles import allows
from core.models import JobRun
from delivery.loop import SENDER
from delivery.models import ChannelRequest, ChannelState, DeliverySettings
from monitor.models import Monitor

register = template.Library()
PATIENCE = timedelta(minutes=2)


@register.inclusion_tag("delivery/notice.html", takes_context=True)
def delivery_notice(context):
    """Cảnh báo không ra được ngoài thì phải nói ngay trên trang."""
    if not Monitor.objects.running().exists():
        return {}
    setup = DeliverySettings.load()
    ready = setup.ready_channels()
    can_fix = allows(context["request"].user, "kg", 4)
    if not ready:
        return {"missing": True, "can_fix": can_fix}
    now = timezone.now()
    if not JobRun.objects.filter(name=SENDER, last_success_at__gt=now - PATIENCE).exists():
        return {"stopped": True}
    names = [*ready, *([] if setup.is_ping_paused else [ChannelState.PING])]
    rows = ChannelState.objects.filter(name__in=names, failing_since__isnull=False)
    last_pause = ChannelRequest.objects.filter(kind="pause").last()
    return {
        "failing": [(setup.channel_name(row.name), row) for row in rows],
        "can_fix": can_fix,
        "paused": setup.is_ping_paused,
        "pause_error": last_pause.error if last_pause else "",
    }
