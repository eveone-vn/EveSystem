from django import template
from django.db.models import Count, Q

from alerts.models import Incident, Level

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
