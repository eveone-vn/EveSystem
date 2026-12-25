"""Tìm nhanh Ctrl + K: đúng dòng, đúng thứ tự, không đưa dòng người dùng không mở được."""

from django.db import connection
from django.test.utils import CaptureQueriesContext

from accounts.tests.helpers import HttpsClient
from alerts.tests.test_panel import AlertTestCase
from ipam.models import IpAddress, Subnet
from work import finder
from work.models import Task


class FinderTests(AlertTestCase):
    def find(self, text, user=None):
        return dict(finder.find(text, user or self.user))

    def titles(self, text, group, user=None):
        return [row["title"] for row in self.find(text, user).get(group, [])]

    def test_nothing_typed_shows_actions_and_open_incidents(self):
        found = self.find("")
        self.assertEqual(found["Thao tác"][0]["title"], "Ghi nhanh việc")
        self.assertEqual(found["Sự cố đang mở"][0]["url"], f"/su-co/{self.lost.pk}/cho-loi")

    def test_device_whose_name_starts_with_the_text_comes_first(self):
        self.add("A-SAU-SW")
        rows = self.find("sw")["Thiết bị"]
        self.assertEqual([row["title"] for row in rows], ["SW-KHO", "A-SAU-SW"])
        self.assertEqual(rows[0]["level"], "danger")
        self.assertEqual(rows[1]["level"], "")

    def test_verb_before_the_device_name_opens_that_page(self):
        for text, url in (
            ("ssh sw-kho", f"/thiet-bi/{self.switch.pk}/ssh"),
            ("Kết nối sw-kho", f"/thiet-bi/{self.switch.pk}/ssh"),
            ("cổng sw-kho", f"/cong-switch/{self.switch.pk}"),
            ("so do sw-kho", f"/so-do?dia-diem={self.site.pk}&thiet-bi={self.switch.pk}"),
            ("ghi việc sw-kho", f"/ghi-nhanh?thiet-bi={self.switch.pk}"),
        ):
            with self.subTest(text=text):
                rows = self.find(text)["Thao tác"]
                self.assertEqual([row["url"] for row in rows], [url])

    def test_verb_lists_only_devices_it_works_on(self):
        for number in range(6):
            self.add(f"A-{number}", "wifi")
        self.assertEqual(self.titles("cong", "Thao tác"), [])
        self.assertEqual(self.titles("cong kho", "Thao tác"), ["Cổng của SW-KHO"])

    def test_words_without_accents_find_pages_and_actions(self):
        self.assertEqual(self.titles("nguong", "Mở trang, thao tác"), ["Ngưỡng cảnh báo"])
        self.assertIn("Sự cố", self.titles("su co", "Mở trang, thao tác"))
        self.assertIn("Kênh gửi cảnh báo", self.titles("zalo", "Mở trang, thao tác"))

    def test_every_line_opens_for_the_person_who_sees_it(self):
        for is_admin in (True, False):
            self.user.is_superuser = is_admin
            self.user.save()
            lines = finder._commands("", self.user)
            lines += finder._doings(self.switch, self.user).values()
            for line in lines:
                with self.subTest(is_admin=is_admin, line=line["title"]):
                    answer = self.client.get(line["url"])
                    # Trang kết nối hỏi thêm Face ID nên chuyển sang bước đó.
                    self.assertIn(answer.status_code, (200, 302))
                    if answer.status_code == 302:
                        self.assertTrue(is_admin and line["url"].endswith("/ssh"))
        self.assertNotIn("connect", finder._doings(self.switch, self.user))

    def test_addresses_and_tasks(self):
        subnet = Subnet.objects.create(site=self.site, name="LAN", network="10.9.0.0/24")
        IpAddress.objects.create(subnet=subnet, address="10.9.0.7", name="Máy in tầng 2")
        Task.objects.create(
            kind="repair", title="Thay nguồn switch", worked_on="2026-12-01", assignee=self.user
        )
        self.assertEqual(self.titles("10.9.0.7", "IP đã ghi"), ["10.9.0.7"])
        self.assertEqual(self.titles("thay nguon", "Việc"), ["Thay nguồn switch"])

    def test_answer_is_escaped_and_the_number_of_queries_stays_small(self):
        for number in range(8):
            self.add(f"SW-{number}")
        with CaptureQueriesContext(
            connection,
        ) as few:
            finder.find("sw", self.user)
        self.assertLessEqual(len(few), 5)
        answer = self.client.get("/tim/nhanh", {"tim": "<b>không có"})
        self.assertContains(answer, "&lt;b&gt;không có")

    def test_signed_out_visitor_gets_nothing(self):
        self.assertEqual(HttpsClient().get("/tim/nhanh?tim=sw").status_code, 302)
