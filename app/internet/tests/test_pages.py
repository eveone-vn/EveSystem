from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from accounts.tests.helpers import AccountTestCase
from diagram.models import InternetLine
from internet import quality
from internet.models import NetSettings, SpeedTest
from inventory.models import Device, Site
from monitor.tests.helpers import FakePrometheus

FORM = {
    "places": "1.1.1.1\n8.8.4.4",
    "first_at": "06:15",
    "second_at": "",
    "server": "",
    "plan_down": "500",
    "plan_up": "500",
    "is_on": "on",
}


def rows(ms=20, loss=0, jitter=1, target="1.1.1.1"):
    label = {"target": target}
    return {
        "eve:net:ms": [(label, ms)],
        "eve:net:loss_percent": [(label, loss)],
        "eve:net:jitter_ms": [(label, jitter)],
    }


class InternetTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        self.sign_in()

    def as_staff(self):
        get_user_model().objects.update(is_superuser=False)

    def test_page(self):
        self.as_staff()
        SpeedTest.objects.create(state="done", down=482.4, up=201, ping=31, server="Singapore")
        answer = self.client.get(reverse("internet"))
        self.assertContains(answer, "482,4 Mbps")
        self.assertNotContains(answer, "Chạy ngay")
        self.assertNotContains(answer, 'name="places"')

    def test_now(self):
        site = Site.objects.create(name="Trụ sở")
        device = Device.objects.create(name="FW-01", kind="firewall", site=site)
        InternetLine.objects.create(device=device, name="FTTH", port="wan1")
        port = {"device": device.pk, "port": "wan1"}
        self.prometheus.rows = rows() | {
            "eve:port:up": [(port, 1)],
            "eve:port:in_bps": [(port, 3.2e8)],
        }
        answer = self.client.get(reverse("internet-luc-nay"))
        self.assertContains(answer, "Đang tốt")
        self.assertContains(answer, "Đang nối")
        self.assertContains(answer, "320 Mbps")
        self.prometheus.is_down = True
        self.assertEqual(self.client.get(reverse("internet-luc-nay")).status_code, 503)

    def test_levels(self):
        for values, level, said in (
            ({}, "ok", "Đang tốt"),
            ({"loss": 2}, "warning", "Đang mất gói"),
            ({"loss": 8}, "danger", "Đang mất gói"),
            ({"loss": 100}, "danger", "Mất Internet"),
            ({"ms": 200}, "warning", "Trả lời chậm"),
            ({"jitter": 40}, "warning", "Độ trễ dao động"),
        ):
            with self.subTest(said=said, values=values):
                self.prometheus.rows = rows(**values)
                target = quality.best(quality.targets())
                self.assertEqual((target.level, quality.said(target)), (level, said))

    def test_one_dead_target_is_not_an_outage(self):
        self.prometheus.rows = {
            "eve:net:ms": [({"target": "8.8.8.8"}, 25)],
            "eve:net:loss_percent": [({"target": "1.1.1.1"}, 100), ({"target": "8.8.8.8"}, 0)],
        }
        self.assertEqual(quality.said(quality.best(quality.targets())), "Đang tốt")

    def test_robot_says_it_too(self):
        SpeedTest.objects.create(state="done", down=482.4, up=201, ping=31)
        self.prometheus.rows = rows(ms=20, loss=2)
        answer = self.client.post(reverse("robot-noi"), {"nut": "internet"})
        self.assertContains(answer, "đang mất gói")
        self.assertContains(answer, "482/201 Mbps")

    def test_charts(self):
        self.prometheus.rows = rows(ms=[[0, 20]])
        answer = self.client.get(reverse("internet-bieu-do", args=["tra-loi"]))
        self.assertEqual(answer.json()["lines"][0]["name"], "Cloudflare")
        self.assertEqual(
            self.client.get(reverse("internet-bieu-do", args=["khac"])).status_code, 404
        )

    def test_run_now_is_for_super_admin(self):
        address = reverse("internet-do-ngay")
        self.as_staff()
        self.assertEqual(self.client.post(address).status_code, 403)
        get_user_model().objects.update(is_superuser=True)
        self.assertEqual(self.client.get(address).status_code, 405)
        self.client.post(address)
        test = SpeedTest.objects.get()
        self.assertEqual((test.state, test.by), ("waiting", get_user_model().objects.get()))
        self.assertContains(self.client.get(reverse("internet-toc-do")), "hx-get")
        answer = self.client.post(address, follow=True)
        self.assertContains(answer, "cách nhau ít nhất 10 phút")
        self.assertEqual(SpeedTest.objects.count(), 1)

    def test_settings(self):
        self.as_staff()
        self.client.post(reverse("internet"), FORM)
        self.assertFalse(NetSettings.objects.exists())
        get_user_model().objects.update(is_superuser=True)
        self.assertRedirects(self.client.post(reverse("internet"), FORM), reverse("internet"))
        setup = NetSettings.load()
        self.assertEqual(setup.targets, ["1.1.1.1", "8.8.4.4"])
        self.assertEqual((setup.plan_down, len(setup.times)), (500, 1))
        for places in ("10.0.0.1", "eveone.vn", "", "1.1.1.1 1.0.0.1 8.8.8.8 8.8.4.4"):
            with self.subTest(places=places):
                answer = self.client.post(reverse("internet"), FORM | {"places": places})
                self.assertTrue(answer.context["form"].errors)

    def test_plan(self):
        now = timezone.now()
        test = SpeedTest(state="done", down=480, up=100, created_at=now, ended_at=now)
        self.assertIsNone(quality.percent_of_plan(test, NetSettings()))
        self.assertEqual(quality.percent_of_plan(test, NetSettings(plan_down=500)), 96)
