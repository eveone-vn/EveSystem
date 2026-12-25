"""Nội dung điền sẵn cho bản tóm tắt sự cố, lấy từ những gì EveSystem đã ghi lại."""

from django.utils import timezone

from accounts.roles import allows
from alerts import advice
from alerts.models import IncidentEvent, Kind, Level
from monitor.templatetags.so_lieu import khoang

from .models import IncidentBrief

MOST_LINES = 20
MOST = 4000
Event = IncidentEvent.Kind
# Gửi tin, giữ tin là chuyện của EveSystem, người đọc báo cáo không cần.
UNTOLD = (Event.SENT, Event.HELD)


def _line(moment, text):
    return f"{timezone.localtime(moment):%H:%M %d/%m}: {text}"


def _story(incident):
    events = list(incident.events.exclude(kind__in=UNTOLD))
    if not events:
        lines = [_line(incident.started_at, incident.title)]
        if incident.ended_at:
            lines.append(_line(incident.ended_at, "đã hết"))
        return "\n".join(lines)
    lines = [_line(event.at, event.text) for event in events]
    if len(lines) > MOST_LINES:
        skipped = len(lines) - MOST_LINES + 1
        lines = [*lines[:10], f"(bỏ bớt {skipped} dòng)", *lines[-(MOST_LINES - 11) :]]
    return "\n".join(lines)


def _impact(incident):
    lines = [] if incident.kind == Kind.REBOOT else [f"Kéo dài {khoang(incident.lasted)}"]
    if found := advice.hurt(incident):
        lines.append(found)
    return "\n".join(lines)


def _cause(incident, user):
    """Chỉ là việc xảy ra ngay trước đó. Kết luận là của người viết."""
    rows = advice.nearby_changes(incident) if allows(user, "nt") else []
    if not rows:
        return ""
    lines = [_line(row.ended_at, f"{row.device.name}: {row.what}") for row in rows]
    return "\n".join(["Cấu hình vừa đổi trước đó, cần kiểm tra:", *lines])


def _fix(incident):
    task = incident.task
    if task is None or task.cancel_reason:
        return ""
    return "\n".join(filter(None, [task.result, *(note.text for note in task.notes.all())]))


def first_draft(incident, user):
    """Các ô điền sẵn, người trực sửa lại rồi mới lưu."""
    texts = {
        "what": _story(incident),
        "impact": _impact(incident),
        "cause": _cause(incident, user),
        "fix": _fix(incident),
        "prevent": "",
    }
    return {name: text[:MOST] for name, text in texts.items()}


def missing(incidents):
    """Sự cố Khẩn cấp đã hết mà chưa ai viết tóm tắt."""
    ended = [row for row in incidents if row.level == Level.CRITICAL and row.ended_at]
    written = set(
        IncidentBrief.objects.filter(incident__in=ended).values_list("incident_id", flat=True)
    )
    return [row for row in ended if row.pk not in written]
