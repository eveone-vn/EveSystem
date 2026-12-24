from django import template
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Hình lấy từ bản mẫu màn hình đã duyệt.
ICONS = {
    "device": (
        '<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h.01M7 17.5h.01"/>'
    ),
    "work": ('<path d="M9 6h12M9 12h12M9 18h12M3 6l1 1 2-2M3 12l1 1 2-2M3 18l1 1 2-2"/>'),
    "sop": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5"/>'
    ),
    "expiry": (
        '<path d="M6 3h12M6 21h12M7 3c0 5 10 6 10 9s-10 4-10 9M17 3c0 5-10 6-10 9s10 4 10 9"/>'
    ),
    "report": ('<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'),
    "more": ('<path d="M4 7h16M4 12h16M4 17h16"/>'),
    "camera": (
        '<path d="M3 8a2 2 0 0 1 2-2h2l2-3h6l2 3h2a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><circle cx="12" cy="13" r="4"/>'
    ),
    "place": (
        '<path d="M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.800 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>'
    ),
    "maintenance": ('<path d="M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5M12 7v5l3 2"/>'),
    "repair": (
        '<path d="M14.5 6.5a4 4 0 0 0-5 5L3 18l3 3 6.500-6.500a4 4 0 0 0 5-5L15 12l-3-3z"/>'
    ),
    "support": (
        '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.500 2.300c-.7.4-1 .9-1 1.700M12 17h.01"/>'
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
    "link": ('<path d="M9 7V3M15 7V3M6 7h12v4a6 6 0 0 1-12 0zM12 17v4"/>'),
    "eye": (
        '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>'
    ),
    "check": ('<path d="M4 12l5 5L20 6"/>'),
    "warning": ('<path d="M12 3l10 18H2zM12 10v5M12 18h.01"/>'),
    "back": ('<path d="M15 5l-7 7 7 7"/>'),
    "download": ('<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>'),
    "shield": ('<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.500-1-8-4-8-9V6z"/>'),
    "brain": (
        '<path d="M4 5a2 2 0 0 1 2-2h13v18H6a2 2 0 0 1-2-2zM4 19a2 2 0 0 1 2-2h13M8 7h7M8 11h5"/>'
    ),
    "ai": (
        '<path d="M4 5h16v11H9l-5 4zM12 7.500l1 2.500 2.500 1-2.500 1-1 2.500-1-2.500-2.500-1 2.500-1z"/>'
    ),
    "run": ('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>'),
    "pin": ('<path d="M9 3h6l-1 6 4 4H6l4-4zM12 13v8"/>'),
    "logout": ('<path d="M10 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h5M15 8l4 4-4 4M19 12H9"/>'),
    "dash": (
        '<rect x="3" y="3" width="8" height="10" rx="1.500"/><rect x="13" y="3" width="8" height="6" rx="1.500"/><rect x="13" y="11" width="8" height="10" rx="1.500"/><rect x="3" y="15" width="8" height="6" rx="1.500"/>'
    ),
    "bell": ('<path d="M6 9a6 6 0 0 1 12 0c0 6 2 7 2 7H4s2-1 2-7M10 20a2 2 0 0 0 4 0"/>'),
    "wait": ('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
    "hide": (
        '<path d="M3 3l18 18M10 5.200A10 10 0 0 1 12 5c6 0 10 7 10 7a18 18 0 0 1-3 3.700M6 7.500A17 17 0 0 0 2 12s4 7 10 7c1.500 0 2.800-.4 4-1"/>'
    ),
    "right": ('<path d="M9 5l7 7-7 7"/>'),
    "wide": ('<path d="M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"/>'),
    "thin": ('<path d="M3 12h6M15 12h6M6 8l4 4-4 4M18 8l-4 4 4 4"/>'),
    "edit": ('<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>'),
    "send": ('<path d="M21 3L10 14M21 3l-7 18-4-7-7-4z"/>'),
    "pause": ('<path d="M8 5v14M16 5v14"/>'),
    "backup": (
        '<path d="M4 7c0-2 16-2 16 0v10c0 2-16 2-16 0zM4 7c0 2 16 2 16 0M4 12c0 2 16 2 16 0"/>'
    ),
    "up": ('<path d="M5 15l7-7 7 7"/>'),
    "down": ('<path d="M5 9l7 7 7-7"/>'),
    "tall": ('<path d="M12 3v18M8 7l4-4 4 4M8 17l4 4 4-4"/>'),
    "short": ('<path d="M12 3v6M12 15v6M8 6l4 4 4-4M8 18l4-4 4 4"/>'),
    "close": ('<path d="M6 6l12 12M18 6L6 18"/>'),
}


@register.simple_tag
def icon(name):
    """Hình nhỏ đi kèm chữ, trình đọc màn hình bỏ qua."""
    return format_html(
        '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24">{}</svg>',
        mark_safe(ICONS[name]),  # noqa: S308 (nội dung cố định trong file này)
    )


@register.inclusion_tag("parts/clock.html")
def clock():
    """Giờ máy chủ, trình duyệt lấy làm mốc rồi tự chạy tiếp."""
    now = timezone.now()
    return {"now": now, "stamp": f"{now.timestamp() * 1000:.0f}"}
