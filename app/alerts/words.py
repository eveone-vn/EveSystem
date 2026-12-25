"""Câu chữ của tin, của phần Diễn biến.

Tin đi qua Zalo, Telegram, Gmail nên chỉ có tên thiết bị, địa điểm, mức, thời gian,
đường dẫn nội bộ. Không đưa IP của thiết bị, tài khoản, cấu hình vào đây.
"""

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from monitor.templatetags.so_lieu import khoang

from .models import TOLD_ONCE, Kind, Message

SHOWN = 10


def link(path):
    return f"https://{settings.EVE_HOST}{path}"


def clock(moment, now=None):
    """09:12 nếu là hôm nay, 09:12 ngày 22/12 nếu là ngày khác."""
    local = timezone.localtime(moment)
    if now and local.date() == timezone.localtime(now).date():
        return f"{local:%H:%M}"
    return f"{local:%H:%M} ngày {local:%d/%m}"


def opening(incident, finding):
    seconds = int(finding.since.total_seconds())
    waited = f"{seconds} giây" if seconds < 120 else khoang(seconds)
    if incident.kind == Kind.LOST:
        return f"{incident.device} không trả lời trong {waited}"
    if incident.kind == Kind.SITE:
        text = f"{incident.device} không trả lời trong {waited}, là cửa ngõ của địa điểm"
        return f"{text}. {behind(incident)}" if incident.behind else text
    if incident.kind == Kind.ALL:
        return f"Cả {incident.behind} thiết bị đang giám sát không trả lời"
    if incident.parts:
        return f"{incident.title}: {', '.join(incident.parts)}"[:500]
    return incident.title


def behind(incident):
    return f"{incident.behind} thiết bị phía sau tạm không kiểm tra được, không báo riêng"


def _place(incident):
    if incident.site and incident.kind != Kind.SITE:
        return incident.site.name
    return ""


def _one(message, incident, now):
    level = incident.get_level_display().upper()
    head = f"{level}: {incident.title}"
    lines = []
    if place := _place(incident):
        lines.append(f"Địa điểm: {place}")
    if message.kind == Message.Kind.RECOVERY:
        head = f"ĐÃ HẾT: {incident.title}"
        lines.append(f"Kéo dài: {khoang(incident.lasted)}")
        lines.append(f"Từ {clock(incident.started_at, now)} tới {clock(incident.ended_at, now)}")
        return head, lines
    start = "Khởi động lúc" if incident.kind == Kind.REBOOT else "Bắt đầu"
    lines.append(f"{start}: {timezone.localtime(incident.started_at):%H:%M, %d/%m/%Y}")
    if incident.kind == Kind.SITE and incident.behind:
        lines.append(behind(incident))
    if incident.kind == Kind.UNREAD:
        lines.append("Cảnh báo ổ đĩa, CPU, RAM, phần cứng của thiết bị này đang tạm ngừng")
    if incident.kind == Kind.ALL:
        lines.append("Kiểm tra đường mạng của máy chủ EveSystem trước")
    if incident.parts:
        lines.append(f"Bộ phận: {', '.join(incident.parts)}")
    if message.kind == Message.Kind.REMINDER:
        head = f"NHẮC LẦN {incident.reminders}, {head}"
        lines.append(f"Đã kéo dài {khoang((now - incident.started_at).total_seconds())}")
    if incident.ended_at:
        lines.append(f"Đã hết lúc {clock(incident.ended_at, now)}")
    return head, lines


def _many(message, incidents, now):
    is_critical = any(item.is_critical for item in incidents)
    level = "KHẨN CẤP" if is_critical else "CẢNH BÁO"
    start = {
        Message.Kind.ALERT: level,
        Message.Kind.REMINDER: f"NHẮC LẠI, {level}",
        Message.Kind.RECOVERY: "ĐÃ HẾT",
    }[message.kind]
    place = f" ở {message.site.name}" if message.site else ""
    head = f"{start}: {len(incidents)} sự cố{place}"
    ordered = sorted(incidents, key=lambda item: not item.is_critical)
    lines = []
    for item in ordered[:SHOWN]:
        if message.kind == Message.Kind.RECOVERY:
            tail = f"kéo dài {khoang(item.lasted)}"
        else:
            tail = f"từ {clock(item.started_at, now)}"
        lines.append(f"- {item.title}, {tail}")
    if len(ordered) > SHOWN:
        lines.append(f"- còn {len(ordered) - SHOWN} sự cố nữa")
    return head, lines


def _path(message, incident):
    """Còn sự cố thì mở thẳng chỗ lỗi, đã hết thì mở trang diễn biến."""
    if message.kind == Message.Kind.RECOVERY:
        return incident.get_absolute_url()
    return reverse("su-co-cho-loi", args=[incident.pk])


def compose(message, incidents, now):
    """(tiêu đề, nội dung). Nội dung dùng chung cho chat, email."""
    if len(incidents) == 1:
        head, lines = _one(message, incidents[0], now)
        path = _path(message, incidents[0])
    else:
        head, lines = _many(message, incidents, now)
        path = reverse("su-co")
    needs_ack = any(item.kind not in TOLD_ONCE for item in incidents)
    is_over = message.kind == Message.Kind.RECOVERY
    ask = "Mở chỗ lỗi, bấm Nhận xử lý" if needs_ack and not is_over else "Xem lại"
    return head[:300], "\n".join([head, *lines, f"{ask}: {link(path)}"])
