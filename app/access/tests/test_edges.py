"""Số liệu, nhật ký nằm ngoài CSDL cũng theo chi nhánh. Mỗi chi nhánh một mức quyền khác nhau."""

from datetime import timedelta

from django.utils import timezone

from access import scope
from access.rights import rights_of
from assistant.models import AiSettings, Ask
from core.tests import containers
from inventory.models import Device, Site
from inventory.tests.test_devices import InventoryTestCase
from logs import store
from monitor import prometheus

from .helpers import hire, role_of


class EdgeCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.far = Site.objects.create(name="Chi nhánh xa")
        self.near = self.make("SW-GAN", self.hq, "10.1.0.2")
        self.away = self.make("SW-XA", self.far, "10.2.0.2")

    def make(self, name, site, ip):
        return Device.objects.create(name=name, site=site, kind="switch", mgmt_ip=ip)


class NumbersTests(EdgeCase):
    def seen(self, read, user):
        rights = rights_of(user)
        # Chủ bảng không bị giới hạn, tài khoản của trang web mới bị.
        with containers.inside("eve_app"), scope.only(rights.places, rights):
            return read()

    def test_prometheus_answers_only_about_visible_devices(self):
        rows = [{"metric": {"device": str(d.pk)}, "value": [0, "1"]} for d in Device.objects.all()]
        rows.append({"metric": {}, "value": [0, "5"]})
        self.assertEqual(prometheus._only_visible(rows), rows)
        found = self.seen(lambda: prometheus._only_visible(rows), hire("ha", role_of(2), self.hq))
        marks = {row["metric"].get("device") for row in found}
        self.assertIn(str(self.near.pk), marks)
        self.assertNotIn(str(self.away.pk), marks)

    def test_logs_are_asked_only_for_visible_addresses(self):
        now = timezone.now()
        look = store.Look(store.stamp(now - timedelta(hours=1)), store.stamp(now))
        self.assertNotIn("remote_ip", look.query)
        text = self.seen(lambda: look.query, hire("ha", role_of(2), self.hq))
        self.assertIn("10.1.0.2", text)
        self.assertNotIn("10.2.0.2", text)
        chosen = store.Look(look.start, look.end, addresses=("10.2.0.2",))
        text = self.seen(lambda: chosen.query, hire("na", role_of(2), self.hq))
        self.assertIn('remote_ip:in("")', text)

    def test_a_question_to_ai_is_seen_only_by_the_one_who_asked(self):
        me, now = hire("ha", role_of(2), self.hq), timezone.now()
        for user in (me, self.user):
            Ask.objects.create(
                job="explain", title="SW-XA mất kết nối", user=user, cost=1, started_at=now
            )
        owners = self.seen(lambda: list(Ask.objects.values_list("user", flat=True)), me)
        self.assertEqual(owners, [me.pk])
        # Trần tiền AI vẫn tính cả câu của người khác.
        self.assertEqual(self.seen(AiSettings.spent, me), 2)


class UnevenTests(EdgeCase):
    """Ở trụ sở chỉ xem, ở chi nhánh xa toàn quyền."""

    def setUp(self):
        super().setUp()
        own = [("tb", 1, self.hq), ("tb", 4, self.far)]
        self.uneven = self.client_of(hire("ha", role_of(1), self.hq, self.far, own=own))

    def test_each_device_shows_only_what_works_there(self):
        for device, count in ((self.near, 0), (self.away, 1)):
            url = device.get_absolute_url()
            page = self.uneven.get(url)
            self.assertContains(page, device.name)
            self.assertEqual(f'href="{url}/sua"' in page.content.decode(), bool(count), device)

    def test_changes_reach_only_the_branch_with_rights(self):
        self.assertEqual(self.uneven.get(f"{self.away.get_absolute_url()}/sua").status_code, 200)
        self.assertEqual(self.uneven.post(f"{self.near.get_absolute_url()}/sua").status_code, 404)

    def test_a_device_cannot_be_moved_into_a_branch_without_rights(self):
        url = f"{self.away.get_absolute_url()}/sua"
        page = self.uneven.get(url)
        self.assertContains(page, f'<option value="{self.far.pk}"')
        body = {"name": "SW-XA", "kind": "switch", "site": self.hq.pk, "is_active": "on"}
        self.uneven.post(url, body)
        self.away.refresh_from_db()
        self.assertEqual(self.away.site, self.far)
