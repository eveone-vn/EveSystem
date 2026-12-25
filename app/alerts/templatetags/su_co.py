from django import template
from django.db.models import Count, Q

from alerts import advice
from alerts.fixes import PARAM, fixes
from alerts.models import Incident, Level
from core.params import id_param

register = template.Library()


@register.simple_tag
def incident_count():
    """Số sự cố đang mở, hiện cạnh mục Sự cố trên menu."""
    return Incident.objects.open().aggregate(
        total=Count("pk"),
        critical=Count("pk", filter=Q(level=Level.CRITICAL)),
        warning=Count("pk", filter=Q(level=Level.WARNING)),
    )


@register.inclusion_tag("alerts/open_rows.html")
def open_incidents(limit=3):
    """Sự cố đang mở, mức Khẩn cấp đứng trước."""
    rows = Incident.objects.open().select_related("site", "acked_by")
    return {"rows": rows.order_by("level", "-started_at")[:limit]}


@register.inclusion_tag("alerts/guide.html", takes_context=True)
def incident_guide(context):
    """Dải hướng dẫn ở trang mở từ một cảnh báo: đang lỗi gì, làm gì trước, nút sửa nhanh."""
    request = context["request"]
    pk = id_param(request, PARAM)
    rows = Incident.objects.select_related("device", "site", "acked_by")
    incident = rows.filter(pk=pk).first() if pk else None
    if not incident:
        return {}
    return {
        "incident": incident,
        "steps": advice.steps(incident),
        "fixes": fixes(incident, request.user) if incident.is_open else [],
        "here": request.get_full_path(),
        "csrf_token": context.get("csrf_token"),
    }
