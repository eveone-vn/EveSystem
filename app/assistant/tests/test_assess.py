"""AI tóm tắt bản đánh giá: chỉ viết lại điểm đã chấm, tên thiết bị được che trước khi gửi."""

from assistant.models import Ask, State
from brain.models import Kind, NotForAi
from diagram.models import InternetLine, Link
from monitor.tests.helpers import FakePrometheus

from .helpers import AssistantTestCase


class AssessmentTests(AssistantTestCase):
    def setUp(self):
        super().setUp()
        self.connect()
        FakePrometheus(self)
        self.fw = self.add_device(mgmt_ip="10.77.0.1")
        self.core = self.add_device("SW-CORE", kind="switch")
        Link.objects.create(a=self.fw, b=self.core)
        InternetLine.objects.create(device=self.fw, name="FPT", speed="400 Mbps")

    def ask(self):
        page = self.client.post(f"/hoi-ai/tu/assess/diagram/{self.hq.pk}")
        self.assertEqual(page.status_code, 302)
        return Ask.objects.latest("pk")

    def test_page_has_the_button(self):
        page = self.client.get(f"/so-do/danh-gia?dia-diem={self.hq.pk}")
        self.assertContains(page, "Nhờ AI tóm tắt")
        self.assertContains(page, f"/hoi-ai/tu/assess/diagram/{self.hq.pk}")

    def test_sends_the_marks_and_hides_names(self):
        self.will_say("Hệ thống đang ở mức rủi ro cao.")
        ask = self.finish(self.ask())
        self.assertEqual(ask.state, State.DONE, ask.error)
        body = str(self.sent()[2])
        self.assertIn("Có hai đường Internet: Chưa đạt", body)
        self.assertIn("Chưa rõ", body)
        for secret in (self.fw.name, "SW-CORE", self.hq.name, "10.77.0.1"):
            self.assertNotIn(secret, body)
        self.assertContains(self.client.get(f"/hoi-ai/{ask.pk}"), "rủi ro cao")

    def test_closed_device_is_left_out(self):
        NotForAi.objects.create(kind=Kind.DEVICE, object_id=str(self.fw.pk))
        ask = self.ask()
        self.assertNotIn(self.fw.name, ask.data)
        self.assertIn("(không gửi)", ask.data)

    def test_closed_diagram_is_not_sent(self):
        NotForAi.objects.create(kind=Kind.DIAGRAM, object_id=str(self.hq.pk))
        page = self.client.post(f"/hoi-ai/tu/assess/diagram/{self.hq.pk}", follow=True)
        self.assertContains(page, "Không gửi cho AI")
        self.assertRedirects(page, f"/so-do/danh-gia?dia-diem={self.hq.pk}")
        self.assertFalse(Ask.objects.exists())

    def test_staff_cannot_ask(self):
        self.set_admin(False)
        page = self.client.post(f"/hoi-ai/tu/assess/diagram/{self.hq.pk}")
        self.assertEqual(page.status_code, 403)
