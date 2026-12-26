from functools import cache

from django import template
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from accounts.models import Avatar
from core import menu
from core.icons import ICONS
from core.look import GROUP_COOKIE
from eve import VERSION

register = template.Library()


@register.simple_tag
@cache
def icon(name):
    """Hình nhỏ đi kèm chữ, trình đọc màn hình bỏ qua."""
    fill, lines = ICONS[name]
    return format_html(
        '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><g class="f">{}</g>{}</svg>',
        mark_safe(fill),  # noqa: S308 (nội dung cố định trong core/icons.py)
        mark_safe(lines),  # noqa: S308
    )


@register.inclusion_tag("parts/clock.html")
def clock():
    """Giờ máy chủ, trình duyệt tự chạy tiếp theo mốc data-luc của trang."""
    return {"now": timezone.now()}


@register.simple_tag(takes_context=True)
def menu_groups(context):
    """Các nhóm trên menu, mục đang mở có current=True."""
    request = context["request"]
    opened = request.COOKIES.get(GROUP_COOKIE, menu.OPEN_AT_FIRST)
    return menu.groups(request.path, request.user, opened)


@register.simple_tag(takes_context=True)
def settings_groups(context):
    request = context["request"]
    return menu.settings_groups(request.path, request.user)


@register.simple_tag(takes_context=True)
def in_settings(context):
    return menu.in_settings(context["request"].path)


@register.simple_tag
def version():
    return f"v{VERSION}"


@register.inclusion_tag("parts/avatar.html", takes_context=True)
def avatar(context, user):
    """Ảnh đại diện, chưa có ảnh thì hiện chữ cái đầu của tên. Ảnh chỉ chính người đó tải được."""
    if context["request"].user != user:
        return {"url": "", "letter": user.letter}
    if not hasattr(user, "avatar_url"):
        rows = Avatar.objects.filter(user=user).values_list("updated_at", flat=True)
        changed = rows.first()
        user.avatar_url = (
            f"{reverse('anh-dai-dien')}?v={changed.timestamp() * 1_000_000:.0f}" if changed else ""
        )
    return {"url": user.avatar_url, "letter": user.letter}


@register.simple_block_tag
def trong(content, name, title):
    """Khối trang trống: nói rõ vì sao chưa có gì, phần trong thẻ là việc nên làm tiếp."""
    return format_html(
        '<div class="empty"><span class="empty-icon">{}</span><strong>{}</strong>{}</div>',
        icon(name),
        title,
        content,
    )
