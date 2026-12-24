from django import template

from playbooks.rules import Platform
from runs import plan
from runs.models import Brake, Grant, Run

register = template.Library()
RECENT = 5
COLORS = {
    "done": "ok",
    "failed": "danger",
    "stopped": "warning",
    "running": "primary",
    "waiting": "primary",
    "back": "warning",
    "left": "danger",
}


@register.inclusion_tag("runs/stop.html", takes_context=True)
def emergency_stop(context):
    """Nút dừng khẩn cấp trên mọi trang, chỉ hiện khi đang có gì để dừng."""
    return {
        "is_needed": Run.objects.live().exists() or Grant.objects.open().exists(),
        "csrf_token": context.get("csrf_token"),
    }


@register.inclusion_tag("runs/status.html", takes_context=True)
def run_status(context):
    return {
        "brake": Brake.load(),
        "grants": Grant.objects.open().select_related("user").prefetch_related("devices"),
        "csrf_token": context.get("csrf_token"),
    }


@register.inclusion_tag("runs/recent.html")
def run_recent():
    runs = Run.objects.select_related("version", "user", "schedule")
    return {
        "platforms": [(platform.label, not plan.change_refusal(platform)) for platform in Platform],
        "runs": runs.prefetch_related("targets__device")[:RECENT],
    }


@register.filter
def state_color(state):
    return COLORS.get(state, "")
