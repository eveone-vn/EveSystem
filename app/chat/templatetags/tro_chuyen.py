from django import template
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from brain.index import url_of
from chat import reading
from chat.tools import TOOLS, Level

register = template.Library()


@register.simple_tag
def answer_text(chat, text):
    """Đổi nhãn về tên thật, mã trang thành liên kết. Chữ của AI luôn được mã hoá."""
    pieces = reading.cited(chat.reveal(text), chat.user)
    return format_html_join(
        "",
        "{}",
        (
            (format_html('<a href="{}">{}</a>', url_of(entry), piece) if entry else piece,)
            for piece, entry in pieces
        ),
    ) or mark_safe("")


def _pages(lists):
    """Các trang không lặp lại, kèm địa chỉ do EveSystem dựng."""
    found = {(page["kind"], page["id"]): page for pages in lists for page in pages}
    return reading.with_urls(found.values())


@register.simple_tag
def pages_read(turn):
    return _pages(step.pages for step in turn.steps.all())


@register.simple_tag
def pages_closed(turn):
    """Trang khớp mà đang đánh dấu không gửi AI. Báo cho người dùng biết để tự mở."""
    return _pages(step.closed for step in turn.steps.all())


@register.filter
def label_of(step):
    return TOOLS[step.name].label if step.name in TOOLS else "Việc không được phép"


@register.filter
def is_shown(step):
    """Bước chỉ đọc mà đã xong thì không cần thẻ riêng, đã có dòng Đã đọc."""
    tool = TOOLS.get(step.name)
    return tool is None or tool.level != Level.READ or step.state in ("look", "refused")


@register.simple_tag
def answer_plain(chat, text):
    """Câu trả lời dạng chữ, dùng ở trang chỉ xem."""
    return chat.reveal(text)
