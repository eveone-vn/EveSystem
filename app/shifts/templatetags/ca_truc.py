from django import template

from shifts.models import on_duty as find_duty
from shifts.models import waiting

register = template.Library()


@register.inclusion_tag("shifts/notice.html", takes_context=True)
def shift_notice(context):
    """Phiếu đang chờ chính người này nhận."""
    row = waiting()
    user = context["request"].user
    return {"row": row if row and row.receiver_id == user.pk else None}


@register.simple_tag
def on_duty():
    return find_duty()
