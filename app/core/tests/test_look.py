from datetime import UTC, datetime, time

from django.template.loader import render_to_string

from accounts.models import Look
from accounts.tests.helpers import AccountTestCase, HttpsClient
from core.icons import ICONS
from core.look import COOKIE, Choice

PAGE = "/cai-dat/giao-dien"


def at(hour, minute=0):
    """Giờ Việt Nam đổi sang UTC."""
    return datetime(2026, 12, 25, (hour - 7) % 24, minute, tzinfo=UTC)


class HourTests(AccountTestCase):
    def test_follows_vietnam_time(self):
        choice = Choice()
        for hour, minute, dark in ((5, 59, True), (6, 0, False), (17, 59, False), (18, 0, True)):
            self.assertEqual(choice.is_dark(at(hour, minute)), dark, hour)

    def test_night_shift_can_turn_it_around(self):
        choice = Choice(light_from=time(20), dark_from=time(5))
        self.assertFalse(choice.is_dark(at(23)))
        self.assertFalse(choice.is_dark(at(4)))
        self.assertTrue(choice.is_dark(at(12)))

    def test_fixed_background_ignores_the_clock(self):
        self.assertTrue(Choice(background="toi").is_dark(at(12)))
        self.assertFalse(Choice(background="sang").is_dark(at(23)))


class LookTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def send(self, client=None, **data):
        return (client or self.client).post(PAGE, data)

    def other_browser(self):
        client = HttpsClient()
        self.sign_in(client)
        return client

    def test_default_is_eve_blue_by_the_hour(self):
        page = self.client.get(PAGE)
        self.assertContains(page, 'data-mau="eve-blue"')
        self.assertContains(page, 'data-gio="06:00-18:00"')

    def test_account_choice_follows_to_another_machine(self):
        self.send(palette="titan-steel", background="toi", rows="gon", pham_vi="chung")
        page = self.other_browser().get(PAGE)
        self.assertContains(page, 'data-mau="titan-steel" data-nen="toi"')
        self.assertContains(page, 'data-hang="gon"')
        self.assertNotContains(page, "data-gio")

    def test_one_machine_can_differ(self):
        self.send(palette="titan-steel", pham_vi="chung")
        other = self.other_browser()
        self.send(other, palette="forest-mint", pham_vi="rieng")
        self.assertContains(other.get(PAGE), 'data-mau="forest-mint"')
        self.assertContains(self.client.get(PAGE), 'data-mau="titan-steel"')
        self.assertEqual(Look.objects.get().palette, "titan-steel")
        self.send(other, pham_vi="chung", palette="carbon-copper")
        self.assertContains(self.client.get(PAGE), 'data-mau="carbon-copper"')

    def test_quick_panel_changes_one_thing(self):
        self.send(palette="titan-steel", size="lon", pham_vi="chung")
        answer = self.send(background="sang", nhanh="1")
        self.assertEqual((answer.status_code, answer.content), (204, b""))
        row = Look.objects.get()
        self.assertEqual((row.palette, row.background, row.size), ("titan-steel", "sang", "lon"))
        self.assertEqual(self.send(palette="hong", nhanh="1").status_code, 400)

    def test_login_page_keeps_the_last_palette(self):
        self.send(palette="graphite-amber", background="toi", pham_vi="chung")
        self.client.post("/dang-xuat")
        page = self.client.get("/dang-nhap")
        self.assertContains(page, 'data-mau="graphite-amber" data-nen="toi"')
        self.assertContains(HttpsClient().get("/dang-nhap"), 'data-mau="eve-blue"')

    def test_change_on_another_machine_reaches_the_cookie(self):
        other = self.other_browser()
        other.get(PAGE)
        self.send(palette="fiber-aqua", pham_vi="chung")
        other.get(PAGE)
        self.assertIn("fiber-aqua", other.cookies[COOKIE].value)

    def test_strange_values_are_refused(self):
        page = self.client.post(PAGE, {"palette": '"><script>'}, follow=True)
        self.assertContains(page, 'data-mau="eve-blue"')
        self.assertNotContains(page, '"><script>')
        page = self.client.post(PAGE, {"light_from": "07:00", "dark_from": "07:00"}, follow=True)
        self.assertContains(page, "Giờ nền tối phải khác giờ nền sáng")
        self.assertFalse(Look.objects.exists())
        for value in ('rieng"><script>', "rieng.eve-blue.toi.chuan.chuan.2500.1800", "rieng"):
            self.client.cookies[COOKIE] = value
            self.assertContains(self.client.get(PAGE), 'data-mau="eve-blue"')

    def test_new_menu_is_told_until_closed(self):
        self.assertContains(self.client.get("/hom-nay"), "data-told-close")
        self.client.cookies["eve_nhac"] = "016"
        self.assertNotContains(self.client.get("/hom-nay"), "data-told-close")

    def test_error_page_works_without_a_look(self):
        for name in ("400.html", "500.html"):
            self.assertIn("css/mau", render_to_string(name))


class IconTests(AccountTestCase):
    def test_every_icon_has_lines(self):
        for name, (_, lines) in ICONS.items():
            self.assertTrue(lines.startswith("<"), name)
