from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from alerts import notify
from alerts.models import Incident
from core.models import JobRun
from delivery import heartbeat, outbox
from delivery.models import ChannelState, Delivery
from inventory.models import Site
from monitor.watch import WATCHER

from .helpers import FakeInternet, declare


class OutboxTests(TestCase):
    def setUp(self):
        self.internet = FakeInternet(self)
        self.site = Site.objects.create(name="Kho")
        self.now = timezone.now()
        # Bài ở đây dùng giờ thật. Chạy trong ba giờ đầu ngày làm việc thì tin sáng chen vào,
        # làm sai số tin đếm được, nên tắt tin sáng. Tin sáng có bài riêng ở alerts.
        patch = mock.patch("alerts.morning.is_due", return_value=False)
        patch.start()
        self.addCleanup(patch.stop)

    def alert(self, title="SW-KHO mất kết nối", at=None):
        incident = Incident.objects.create(
            kind="lost", level="critical", title=title, site=self.site, item=title,
            started_at=at or self.now,
        )  # fmt: skip
        notify.alert(incident, at or self.now)
        notify.release((at or self.now) + timedelta(minutes=2))
        return incident

    def send(self, **later):
        outbox.send_due(self.now + timedelta(**later))

    def events(self, incident):
        return list(incident.events.values_list("text", flat=True))

    def test_both_channels_get_the_alert(self):
        declare()
        incident = self.alert()
        self.send()
        self.send()
        self.assertEqual(len(self.internet.chats), 1)
        self.assertEqual(self.internet.mails, ["KHẨN CẤP: SW-KHO mất kết nối"])
        self.assertEqual(
            self.events(incident),
            ["Zalo Bot đã nhận tin cảnh báo", "Đã gửi email tin cảnh báo"],
        )

    def test_mail_still_goes_when_chat_is_broken_then_chat_is_tried_again(self):
        declare()
        self.internet.broken["chat"] = "Hỏng"
        incident = self.alert()
        for second in range(0, 300, 5):
            self.send(seconds=second)
        self.assertEqual((len(self.internet.mails), len(self.internet.chats)), (1, 0))
        row = Delivery.objects.get(channel="chat")
        self.assertEqual((row.tries, row.error), (4, "Hỏng"))
        self.assertEqual(len(self.events(incident)), 2)
        self.internet.broken.clear()
        self.send(minutes=10)
        self.assertEqual(len(self.internet.chats), 1)
        self.assertIsNone(ChannelState.objects.get(name="chat").failing_since)

    def test_messages_held_by_an_outage_go_as_one(self):
        declare()
        self.internet.broken = {"chat": "Mất mạng", "mail": "Mất mạng"}
        for number in range(20):
            self.alert(f"SW-{number} mất kết nối", self.now + timedelta(minutes=3 * number))
            self.send(minutes=3 * number)
        self.internet.broken.clear()
        self.send(minutes=90)
        self.assertEqual(len(self.internet.chats), 1)
        self.assertIn("tin gửi trễ", self.internet.chats[0])
        self.assertIn("15 tin cũ hơn", self.internet.chats[0])
        self.assertLess(len(self.internet.chats[0]), 2000)
        counted = Delivery.objects.filter(channel="chat", is_counted=True)
        self.assertEqual(counted.count(), 1)

    def test_very_old_messages_are_dropped(self):
        declare()
        self.internet.broken["chat"] = "Hỏng"
        incident = self.alert()
        self.send()
        self.internet.broken.clear()
        self.send(hours=25)
        self.assertEqual(self.internet.chats, [])
        self.assertIn("Bỏ tin cảnh báo qua Chat: Hỏng", self.events(incident))

    def test_nothing_declared(self):
        incident = self.alert()
        self.assertEqual(Delivery.objects.count(), 0)
        self.assertEqual(
            self.events(incident), ["Chưa khai báo kênh gửi nên tin chỉ hiện trong EveSystem"]
        )

    def test_only_mail(self):
        declare(chat_kind="none")
        self.alert()
        self.send()
        self.assertEqual((len(self.internet.mails), self.internet.chats), (1, []))

    def test_failed_test_message_is_not_retried_and_does_not_block_alerts(self):
        declare()
        self.internet.broken["chat"] = "Sai khoá"
        outbox.queue("thử", "thử", is_test=True, channels=["chat"])
        self.send()
        self.assertEqual(Delivery.objects.get().error, "Sai khoá")
        self.assertFalse(ChannelState.objects.exists())
        self.internet.broken.clear()
        self.alert()
        self.send(seconds=5)
        self.assertEqual(len(self.internet.chats), 1)


class HeartbeatTests(TestCase):
    def setUp(self):
        self.internet = FakeInternet(self)
        self.now = timezone.now()
        declare()

    def beat(self, minutes, watcher=True):
        now = self.now + timedelta(minutes=minutes)
        if watcher:
            JobRun.objects.update_or_create(name=WATCHER, defaults={"last_success_at": now})
        heartbeat.beat(now)

    def test_every_five_minutes(self):
        for minute in range(11):
            self.beat(minute)
        self.assertEqual(self.internet.pings, 3)

    def test_silent_when_eve_cannot_warn(self):
        self.beat(0)
        self.beat(6, watcher=False)
        Incident.objects.create(
            kind="no-data", level="critical", title="x", item="prometheus", started_at=self.now
        )
        self.beat(12)
        self.assertEqual(self.internet.pings, 1)
        self.assertEqual(
            ChannelState.objects.get(name="ping").last_error, "Prometheus không trả lời"
        )
        Incident.objects.update(ended_at=self.now)
        self.beat(14)
        self.assertEqual(self.internet.pings, 2)

    def test_silent_when_every_channel_is_dead(self):
        for name in ("chat", "mail"):
            ChannelState.objects.create(name=name, failing_since=self.now)
        self.beat(10)
        self.beat(16)
        self.assertEqual(self.internet.pings, 1)

    def test_paused(self):
        declare(is_ping_paused=True)
        self.beat(0)
        self.assertEqual(self.internet.pings, 0)
