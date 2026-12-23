"""Gộp sự cố thành tin, định lúc gửi, nhắc lại.

Tin đầu của một địa điểm đi ngay. Trong 1 phút sau đó, sự cố khác cùng địa điểm chờ rồi
đi chung một tin. Tin đã chốt nằm trong bảng Message, container gui-tin lấy ra gửi.
"""

from datetime import timedelta

from delivery import outbox

from .models import Incident, IncidentEvent, Message
from .words import compose

GATHER = timedelta(minutes=1)
# Khoảng cách tới lần nhắc tiếp theo, từ lần thứ tư trở đi vẫn là 4 giờ.
REMIND = (timedelta(minutes=30), timedelta(hours=2), timedelta(hours=4))

Kind = Message.Kind


def _queue(kind, incident, now):
    waiting = Message.objects.filter(kind=kind, site=incident.site_id, released_at=None).first()
    if not waiting:
        last = (
            Message.objects.filter(kind=kind, site=incident.site_id, released_at__gt=now - GATHER)
            .order_by("-released_at")
            .first()
        )
        waiting = Message.objects.create(
            kind=kind, site=incident.site, due_at=last.released_at + GATHER if last else now
        )
    waiting.incidents.add(incident)


def alert(incident, now):
    _queue(Kind.ALERT, incident, now)


def ended(incident, now, silent=False):
    """Báo đã hết, trừ khi chưa từng gửi tin nào về sự cố này."""
    for message in Message.objects.filter(incidents=incident, released_at=None):
        message.incidents.remove(incident)
    if incident.alerted_at and not silent:
        _queue(Kind.RECOVERY, incident, now)


def acked(incident):
    incident.remind_at = None


def unacked(incident, now):
    incident.reminders = 0
    incident.remind_at = now + REMIND[0]


def _remind(now):
    for incident in Incident.objects.open().filter(acked_at=None, remind_at__lte=now):
        incident.reminders += 1
        incident.remind_at = now + REMIND[min(incident.reminders, len(REMIND) - 1)]
        incident.save(update_fields=["reminders", "remind_at"])
        _queue(Kind.REMINDER, incident, now)


def release(now):
    """Chốt nội dung các tin tới giờ gửi. Trả về các tin vừa chốt."""
    _remind(now)
    done = []
    for message in Message.objects.filter(released_at=None, due_at__lte=now):
        incidents = list(message.incidents.select_related("site", "device").order_by("started_at"))
        if message.kind == Kind.REMINDER:
            incidents = [item for item in incidents if item.is_open and not item.acked_at]
        if not incidents:
            message.delete()
            continue
        message.subject, message.text = compose(message, incidents, now)
        message.released_at = now
        message.save()
        is_queued = bool(outbox.queue(message.subject, message.text, message))
        done.append(message)
        for incident in incidents:
            _mark(message, incident, is_queued, now)
    return done


def _mark(message, incident, is_queued, now):
    if message.kind == Kind.ALERT:
        incident.alerted_at = incident.alerted_at or now
        incident.reminders = 0
        incident.remind_at = None if incident.acked_at else now + REMIND[0]
        incident.save(update_fields=["alerted_at", "reminders", "remind_at"])
    if not is_queued:
        text = "Chưa khai báo kênh gửi nên tin chỉ hiện trong EveSystem"
        incident.tell(IncidentEvent.Kind.FAILED, text, at=now)
