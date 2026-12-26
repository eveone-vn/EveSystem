import re

from django import template
from django.template.defaultfilters import floatformat
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from accounts.roles import allows
from assistant.logos import LETTERS, PATHS
from assistant.logos import PICTURES as LOGOS
from assistant.models import AiSettings, Job
from core.templatetags.eve import icon
from masking.mask import LABEL

register = template.Library()
PIECES = re.compile(rf"({LABEL.pattern.replace('(', '(?:')}|\(đã che\))")


@register.inclusion_tag("assistant/buttons.html", takes_context=True)
def ask_ai(context, kind, pk, *jobs):
    """Nút hỏi AI đặt ở trang khác. Tắt AI hoặc không được hỏi AI thì không hiện gì."""
    labels = {Job.EXPLAIN: "Nhờ AI giải thích", Job.FINDING: "Nhờ AI giải thích"}
    labels |= {Job.SUGGEST: "Gợi ý kịch bản", Job.LAYOUT: "AI gợi ý bố trí"}
    labels |= {Job.PACE: "Nhờ AI đề xuất", Job.BRIEF: "Nhờ AI viết"}
    labels |= {Job.ASSESS: "Nhờ AI tóm tắt"}
    is_on = allows(context["request"].user, "tl", 2) and AiSettings.load().is_on
    return {
        "buttons": [(job, labels[job]) for job in jobs] if is_on else [],
        "kind": kind,
        "pk": pk,
        "csrf_token": context.get("csrf_token"),
    }


@register.simple_tag
def ai_is_on():
    return AiSettings.load().is_on


@register.simple_tag
def logo(way):
    """Hình của hãng, đi cạnh tên nên trình đọc màn hình bỏ qua."""
    shape = LOGOS.get(way)
    if shape:
        inside = format_html('<svg viewBox="0 0 24 24"><path d="{}"/></svg>', PATHS[shape])
    elif way in LETTERS:
        inside = LETTERS[way]
    else:
        inside = icon("link")
    return format_html(
        '<span class="logo logo-{}" aria-hidden="true">{}</span>', shape or way, inside
    )


@register.filter
def marked(text):
    """Tô các chỗ đã che. Phần còn lại được mã hoá như chữ thường."""
    pieces = PIECES.split(text)
    return format_html_join(
        "",
        "{}{}{}",
        (
            (mark_safe("<mark>"), piece, mark_safe("</mark>")) if at % 2 else ("", piece, "")
            for at, piece in enumerate(pieces)
        ),
    )


@register.filter
def usd(value):
    """0,0231 đô la mà làm tròn hai số lẻ thì mất nghĩa."""
    return floatformat(value, 2 if value >= 1 or not value else 4)
