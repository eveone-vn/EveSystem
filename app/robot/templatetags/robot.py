from django import template
from django.urls import reverse

from alerts.models import Incident
from core.menu import inside
from robot.models import Choice

register = template.Library()


@register.inclusion_tag("robot/robot.html", takes_context=True)
def robot(context):
    """Robot ở góc phải mọi trang. Trang Trò chuyện đã là chỗ trao đổi nên không cần."""
    request = context["request"]
    if inside(request.path, "tro-chuyen") or inside(request.path, "kiem-tra-tro-chuyen"):
        return {}
    if Choice.objects.filter(user=request.user, is_on=False).exists():
        return {}
    return {
        "is_shown": True,
        "count": Incident.objects.open().count(),
        "url": reverse("robot"),
        "csrf_token": context.get("csrf_token"),
    }
