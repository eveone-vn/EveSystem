"""Một lượt của container gui-tin."""

from datetime import timedelta

from django.utils import timezone

from access import invites
from core.models import JobRun
from reports import mail
from security import feeds

from . import heartbeat, outbox, senders
from .models import ChannelRequest, DeliverySettings
from .senders import SendError

TICK = timedelta(seconds=3)
SENDER = "bo-gui-tin"
# Người bấm nút đã rời trang từ lâu thì không làm nữa.
STALE = timedelta(minutes=2)


def _answer(request, setup):
    if request.kind == ChannelRequest.Kind.FIND:
        request.result = senders.find_chats(setup)
    else:
        senders.pause(setup)


def tick():
    now = timezone.now()
    outbox.send_due(now)
    for request in ChannelRequest.objects.filter(done_at=None):
        try:
            if request.created_at < now - STALE:
                raise SendError("Quá lâu, bấm lại lần nữa")
            _answer(request, DeliverySettings.load())
        except SendError as problem:
            request.error = str(problem)[:300]
        request.done_at = timezone.now()
        request.save()
    mail.send_waiting()
    invites.send_waiting()
    heartbeat.beat()
    feeds.fetch_next(now)
    done = timezone.now()
    JobRun.objects.update_or_create(
        name=SENDER, defaults={"last_run_at": done, "last_success_at": done}
    )
