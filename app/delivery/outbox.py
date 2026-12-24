"""Hàng đợi tin: bộ xét cảnh báo xếp vào, container gui-tin lấy ra gửi.

Chat, email là hai dòng riêng. Kênh này lỗi không làm kênh kia chậm lại.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from alerts.models import IncidentEvent, Message

from . import senders
from .models import Channel, ChannelState, Delivery, DeliverySettings
from .senders import SendError

log = logging.getLogger("eve.delivery")

# Chờ bao lâu sau mỗi lần lỗi liên tiếp, từ lần thứ sáu trở đi vẫn là 15 phút.
WAITS = tuple(timedelta(seconds=s) for s in (30, 60, 120, 300, 600, 900))
# Tin chờ quá lâu thì đi chung với tin khác, quá một ngày thì bỏ.
LATE = timedelta(minutes=5)
TOO_OLD = timedelta(days=1)
SHOWN = 15
Event = IncidentEvent.Kind
WHAT = {
    Message.Kind.ALERT: "tin cảnh báo",
    Message.Kind.REMINDER: "tin nhắc lại",
    Message.Kind.RECOVERY: "tin báo đã hết",
    Message.Kind.MORNING: "tin sáng",
    Message.Kind.CHANGE: "tin thay đổi cấu hình",
}


def queue(subject, text, message=None, is_test=False, channels=None):
    """Xếp tin vào mọi kênh đã khai báo. Trả về các dòng vừa thêm."""
    ready = DeliverySettings.load().ready_channels() if channels is None else channels
    return [
        Delivery.objects.create(
            channel=channel, subject=subject[:300], text=text, message=message, is_test=is_test
        )
        for channel in ready
    ]


def send_due(now=None):
    """Gửi mọi tin đang chờ. Mỗi kênh dừng ở lỗi đầu tiên, chờ rồi thử lại."""
    now = now or timezone.now()
    setup = DeliverySettings.load()
    for channel in Channel.values:
        waiting = Delivery.objects.filter(channel=channel, done_at=None)
        for test in waiting.filter(is_test=True):
            _send(setup, [test], now)
        _drop(waiting.filter(is_test=False, created_at__lt=now - TOO_OLD), now)
        if not setup.is_ready(channel):
            _drop(waiting.filter(is_test=False), now)
            continue
        state = ChannelState.objects.filter(name=channel).first()
        if state and state.retry_at and state.retry_at > now:
            continue
        rows = list(waiting.filter(is_test=False).select_related("message"))
        late = [row for row in rows if row.created_at < now - LATE]
        if len(late) > 1:
            groups = [late, *([row] for row in rows if row not in late)]
        else:
            groups = [[row] for row in rows]
        for group in groups:
            if not _send(setup, group, now):
                break


def _drop(rows, now):
    for row in rows.select_related("message"):
        row.error = row.error or "Kênh này không còn dùng"
        row.done_at = now
        row.save()
        _tell(row, Event.FAILED, f"Bỏ {_what(row)} qua {row.get_channel_display()}: {row.error}")


def _content(rows):
    if len(rows) == 1:
        return rows[0].subject, rows[0].text
    first = timezone.localtime(rows[0].created_at)
    subject = f"{len(rows)} tin gửi trễ từ {first:%H:%M ngày %d/%m}"
    lines = [f"- {timezone.localtime(row.created_at):%H:%M} {row.subject}" for row in rows[-SHOWN:]]
    if len(rows) > SHOWN:
        lines.insert(0, f"- {len(rows) - SHOWN} tin cũ hơn, xem trong EveSystem")
    return subject, "\n".join([subject, *lines])


def _send(setup, rows, now):
    channel = rows[0].channel
    name = setup.channel_name(channel)
    subject, text = _content(rows)
    try:
        if channel == Channel.MAIL:
            senders.send_mail(setup, subject, text)
        else:
            senders.send_chat(setup, text)
    except SendError as problem:
        _failed(channel, name, rows, str(problem)[:300], now)
        return False
    done = timezone.now()
    with transaction.atomic():
        ChannelState.objects.update_or_create(
            name=channel,
            defaults={
                "last_ok_at": done,
                "failing_since": None,
                "failures": 0,
                "retry_at": None,
                "last_error": "",
            },
        )
        for number, row in enumerate(rows):
            row.tries += 1
            row.sent_by, row.done_at, row.error = name, done, ""
            row.is_counted = number == 0
            row.save()
            _tell(row, Event.SENT, f"{received(name)} {_what(row)}")
    return True


def _failed(channel, name, rows, problem, now):
    log.warning("%s: %s", name, problem)
    is_test = rows[0].is_test
    with transaction.atomic():
        if not is_test:
            state, _ = ChannelState.objects.get_or_create(name=channel)
            state.retry_at = now + WAITS[min(state.failures, len(WAITS) - 1)]
            state.failures += 1
            state.failing_since = state.failing_since or now
            state.last_error = problem
            state.save()
        for row in rows:
            row.tries += 1
            row.error = problem
            if is_test:
                row.done_at = now
            row.save()
            if row.tries == 1:
                _tell(row, Event.FAILED, f"{name} chưa gửi được {_what(row)}: {problem}")


def received(name):
    """Email chỉ biết là máy chủ thư đã nhận, chưa chắc người nhận đã thấy."""
    return "Đã gửi email" if name == "Email" else f"{name} đã nhận"


def _what(row):
    return WHAT.get(row.message and row.message.kind, "tin")


def _tell(row, kind, text):
    if row.message:
        for incident in row.message.incidents.all():
            incident.tell(kind, text[:500])
