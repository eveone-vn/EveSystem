from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Hình lấy từ bản mẫu màn hình đã duyệt.
ICONS = {
    "device": (
        '<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h.01M7 17.5h.01"/>'
    ),
    "plus": ('<path d="M12 5v14M5 12h14"/>'),
    "search": ('<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.5-4.5"/>'),
    "open": (
        '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'
    ),
    "upload": ('<path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>'),
    "today": (
        '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M8 2v4M16 2v4M3 10h18M8 15l3 3 5-5"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>'
    ),
    "check": ('<path d="M4 12l5 5L20 6"/>'),
    "warning": ('<path d="M12 3l10 18H2zM12 10v5M12 18h.01"/>'),
    "back": ('<path d="M15 5l-7 7 7 7"/>'),
    "download": ('<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>'),
    "shield": ('<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.500-1-8-4-8-9V6z"/>'),
    "logout": ('<path d="M10 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h5M15 8l4 4-4 4M19 12H9"/>'),
}


@register.simple_tag
def icon(name):
    """Hình nhỏ đi kèm chữ, trình đọc màn hình bỏ qua."""
    return format_html(
        '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24">{}</svg>',
        mark_safe(ICONS[name]),  # noqa: S308 (nội dung cố định trong file này)
    )
