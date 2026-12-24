import io
import json
from datetime import timedelta
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs

from django.utils import timezone

from assistant.models import AiSettings, Ask
from inventory.tests.test_devices import InventoryTestCase
from ipam.models import IpAddress, Subnet
from logs import store, views


def row(at, text, **more):
    return {"_time": store.stamp(at), "_msg": text, "remote_ip": "10.0.0.1"} | more


class LogTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.fw = self.add_device("FG-HN", mgmt_ip="10.0.0.1")
        self.asked, self.answers, self.error = [], {}, None
        self.enterContext(mock.patch.object(store, "urlopen", self.answer))

    def answer(self, url, data, timeout):
        """Kho giả: trả dòng nào là do phần sau dấu | của câu truy vấn."""
        if self.error:
            raise self.error
        query = parse_qs(data.decode())["query"][0]
        self.asked.append(query)
        kind = next(k for k in ("stats by", "stats count", "sort by") if k in query)
        rows = self.answers.get(kind, [])
        return io.BytesIO("\n".join(map(json.dumps, rows)).encode())


class QueryTests(LogTestCase):
    def words(self, text):
        return " ".join(store._words(text))

    def test_words_cannot_change_the_query(self):
        for text in ('a" or *', "x | delete", "a) or (b", '"', "\\", "{a=b}", "_time:9y"):
            for part in store._words(text):
                inner = part.split("i(", 1)[1]
                # Mọi thứ người dùng gõ nằm gọn trong một chuỗi có nháy.
                value, end = json.JSONDecoder().raw_decode(inner)
                self.assertTrue(inner[end:].startswith("*)"), text)
                self.assertIn(value, text)

    def test_words(self):
        self.assertEqual(
            self.words('failed -"port 22" ->'),
            '(i("failed"*) or app_name:i("failed"*)) !(i("port 22"*) or app_name:i("port 22"*))',
        )
        self.assertEqual(len(store._words("a " * 50)), store.MOST_WORDS)

    def test_filters(self):
        second = self.add_device("SW-1", mgmt_ip="10.0.0.2")
        net = Subnet.objects.create(site=second.site, network="10.9.0.0/24", name="LAN")
        IpAddress.objects.create(subnet=net, address="10.9.0.1", device=self.fw)
        self.client.get(f"/nhat-ky?thiet-bi={self.fw.pk}&muc=loi&khoang=24h&tim=login")
        query = self.asked[0]
        for address in ('"10.0.0.1"', '"10.9.0.1"'):
            self.assertIn(address, query)
        self.assertNotIn("10.0.0.2", query)
        self.assertIn("severity:in(0,1,2,3)", query)
        self.client.get("/nhat-ky?ip=10.7.7.7&khoang=la&muc=la")
        self.assertIn('remote_ip:in("10.7.7.7")', self.asked[1])
        self.assertNotIn("severity", self.asked[1])

    def test_device_without_address_asks_nothing(self):
        bare = self.add_device("Máy in", mgmt_ip=None)
        self.assertContains(self.client.get(f"/nhat-ky?thiet-bi={bare.pk}"), "Không có dòng nào")
        self.assertEqual(self.asked, [])

    def test_own_period(self):
        self.client.get("/nhat-ky?khoang=chon&tu=2026-12-24T10:00&den=2026-12-24T11:30")
        self.assertIn("[2026-12-24T03:00:00.000000Z, 2026-12-24T04:30:00.000000Z)", self.asked[0])
        for bad in ("tu=x&den=y", "tu=2026-13-45T10:00", "tu=0001-01-01T00:00"):
            self.assertEqual(self.client.get(f"/nhat-ky?khoang=chon&{bad}").status_code, 200)


class PageTests(LogTestCase):
    def test_lines(self):
        now = timezone.now()
        self.answers["sort by"] = [
            row(now, "login <b>x</b> password=Bi-Mat-9", severity="3", app_name="system,error"),
            row(now - timedelta(minutes=1), "la", remote_ip="10.8.8.8"),
        ]
        page = self.client.get("/nhat-ky").content.decode()
        self.assertIn("2 dòng", page)
        self.assertIn(">FG-HN</a>", page)
        self.assertIn("10.8.8.8", page)
        self.assertIn(">Lỗi</span>", page)
        self.assertIn("login &lt;b&gt;x", page)
        self.assertNotIn("Bi-Mat-9", page)

    def test_level_said_in_the_text_wins(self):
        for text, head, found in (
            ("system,error,critical login failure for user admin", "", 2),
            ("script,info backup error,critical", "", 6),
            ('date=2026-12-24 type="event" level="warning" msg="x"', "5", 4),
            ("thu, info", "3", 3),
            ("khong co muc", "", None),
            ("muc la", "99", None),
        ):
            self.assertEqual(store._severity({"_msg": text, "severity": head}), found, text)

    def test_next_page_goes_on_from_the_last_line(self):
        now = timezone.now()
        self.answers["sort by"] = [row(now - timedelta(seconds=n), f"d{n}") for n in range(200)]
        self.answers["stats count"] = [{"so": "1234"}]
        page = self.client.get("/nhat-ky?tim=d")
        self.assertContains(page, "1234 dòng")
        older = page.context["older"]
        self.client.get(f"/nhat-ky?{older}")
        last = store.stamp(now - timedelta(seconds=199))
        self.assertIn(f", {last})", self.asked[-2])
        self.client.get("/nhat-ky?truoc=*) or (")
        self.assertNotIn("or (", self.asked[-2])

    def test_store_down_or_slow(self):
        for error, text in (
            (URLError("x"), "chưa trả lời"),
            (HTTPError("u", 503, "x", {}, None), "Tìm quá lâu"),
            (TimeoutError(), "Tìm quá lâu"),
        ):
            self.error = error
            self.assertContains(self.client.get("/nhat-ky"), text)
        self.assertContains(self.client.get("/nhat-ky/nguon"), "chưa trả lời")

    def test_sources(self):
        self.add_device("SW-im", mgmt_ip="10.0.0.3")
        now = store.stamp(timezone.now())
        self.answers["stats by"] = [
            {"remote_ip": "10.0.0.1", "so": "7", "cuoi": now},
            {"remote_ip": "10.8.8.8", "so": "3", "cuoi": now},
        ]
        page = self.client.get("/nhat-ky/nguon").content.decode()
        self.assertIn("Chưa biết của ai", page)
        self.assertLess(page.index("10.8.8.8"), page.index("FG-HN"))
        silent = page.split("Chưa gửi")[1]
        self.assertIn("SW-im", silent)
        self.assertNotIn("FG-HN", silent)

    def test_ask_ai_only_makes_a_draft_to_review(self):
        self.answers["sort by"] = [row(timezone.now(), "link down ether1")]
        AiSettings.objects.update_or_create(pk=1, defaults={"is_on": False})
        self.assertNotContains(self.client.get("/nhat-ky"), "Nhờ AI")
        AiSettings.objects.update(is_on=True)
        text = self.client.get("/nhat-ky").context["for_ai"]
        self.assertIn("FG-HN", text)
        self.client.post("/hoi-ai?viec=giai-thich", {"text": text})
        self.assertEqual(Ask.objects.get().state, "review")

    def test_link_from_an_incident(self):
        url = views.around(self.fw.pk, timezone.now())
        self.assertEqual(self.client.get(url).context["period"], "chon")
