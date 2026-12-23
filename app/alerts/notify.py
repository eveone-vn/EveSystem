"""Gộp sự cố thành tin, định lúc gửi, nhắc lại.

Tin đầu của một địa điểm đi ngay. Trong 1 phút sau đó, sự cố khác cùng địa điểm chờ rồi
đi chung một tin. Tin đã chốt nằm trong bảng Message, container gui-tin lấy ra gửi.

Đang bảo trì hoặc ngoài giờ làm việc thì sự cố được đánh dấu is_held: chưa báo, chờ hết giờ.
"""

from datetime import timedelta

from delivery import outbox

from . import morning, tasks
from .models import TOLD_ONCE, Incident, IncidentEvent, Message
from .quiet import Quiet
from .words import compose

GATHER = timedelta(minutes=1)
# Khoảng cách tới lần nhắc tiếp theo, từ lần thứ tư trở đi vẫn là 4 giờ.
REMIND = (timedelta(minutes=30), timedelta(hours=2), timedelta(hours=4))

Kind = Message.Kind
Event = IncidentEvent.Kind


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


def _set_held(incident, is_held, maintenance=None):
    incident.is_held = is_held
    # Hết bảo trì vẫn giữ lại để đếm số cảnh báo không gửi.
    incident.maintenance = maintenance or incident.maintenance
    incident.save(update_fields=["is_held", "maintenance"])


def alert(incident, now):
    if hold := Quiet(now).hold(incident):
        _set_held(incident, True, hold.maintenance)
        incident.tell(Event.HELD, f"Chưa gửi tin: {hold.text}"[:500], at=now)
        return
    _set_held(incident, False)
    _queue(Kind.ALERT, incident, now)


def ended(incident, now, silent=False):
    """Báo đã hết, trừ khi chưa từng gửi tin nào về sự cố này."""
    for message in Message.objects.filter(incidents=incident, released_at=None):
        message.incidents.remove(incident)
    hold = Quiet(now).hold(incident)
    if silent:
        _set_held(incident, False)
    elif not incident.alerted_at:
        # Xảy ra rồi hết ngay ngoài giờ làm việc thì tin sáng vẫn nhắc tới.
        _set_held(incident, bool(incident.is_held and hold and not hold.maintenance))
    elif incident.kind in TOLD_ONCE:
        _set_held(incident, False)
    elif hold:
        _set_held(incident, True)
    else:
        _set_held(incident, False)
        _queue(Kind.RECOVERY, incident, now)


def acked(incident):
    incident.remind_at = None


def unacked(incident, now):
    incident.reminders = 0
    incident.remind_at = now + REMIND[0]


def _remind(quiet):
    now = quiet.now
    for incident in Incident.objects.open().filter(acked_at=None, remind_at__lte=now):
        if hold := quiet.hold(incident):
            incident.remind_at = hold.until
            incident.save(update_fields=["remind_at"])
            continue
        incident.reminders += 1
        incident.remind_at = now + REMIND[min(incident.reminders, len(REMIND) - 1)]
        incident.save(update_fields=["reminders", "remind_at"])
        _queue(Kind.REMINDER, incident, now)


def _send_morning(quiet):
    if not morning.is_due(quiet):
        return []
    message, held = morning.build(quiet)
    outbox.queue(message.subject, message.text, message)
    for incident in held:
        _set_held(incident, False)
        if incident.is_open:
            _told(incident, quiet.now)
    return [message]


def _flush_held(quiet):
    """Hết giờ bảo trì, tới giờ làm việc mà sự cố còn đó thì báo ngay."""
    for incident in Incident.objects.filter(is_held=True):
        if quiet.hold(incident):
            continue
        _set_held(incident, False)
        if incident.is_open:
            _queue(Kind.ALERT, incident, quiet.now)
        elif incident.alerted_at:
            _queue(Kind.RECOVERY, incident, quiet.now)


def release(now):
    """Chốt nội dung các tin tới giờ gửi. Trả về các tin vừa chốt."""
    quiet = Quiet(now)
    done = _send_morning(quiet)
    _flush_held(quiet)
    _remind(quiet)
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
            if message.kind == Kind.ALERT:
                _told(incident, now)
            if not is_queued:
                text = "Chưa khai báo kênh gửi nên tin chỉ hiện trong EveSystem"
                incident.tell(Event.FAILED, text, at=now)
    tasks.create_due(quiet)
    return done


def _told(incident, now):
    incident.alerted_at = incident.alerted_at or now
    incident.reminders = 0
    is_done = incident.acked_at or incident.kind in TOLD_ONCE
    incident.remind_at = None if is_done else now + REMIND[0]
    incident.save(update_fields=["alerted_at", "reminders", "remind_at"])
