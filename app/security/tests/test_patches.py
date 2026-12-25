import json
from datetime import date, datetime, time, timedelta
from io import BytesIO
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.request import Request

from django.db.models import Q
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from brain.models import Entry
from inventory.models import Device
from inventory.tests.test_devices import InventoryTestCase
from security import feeds, products
from security.findings import Seen, reopen_expired, report
from security.models import Feed, Finding, Level, Source, State
from security.patches import compare, unknown_devices
from work.models import Task

TODAY = date(2026, 12, 24)


def moment(day=TODAY, hour=9):
    return timezone.make_aware(datetime.combine(day, time(hour)))


def release(name, end, latest=""):
    """Đúng cấu trúc API v1 của endoflife.date, bỏ những trường không dùng."""
    return {
        "name": name,
        "isEol": bool(end) and end < TODAY.isoformat(),
        "eolFrom": end,
        "latest": {"name": latest, "date": "2026-01-01", "link": None} if latest else None,
    }


FORTIOS = [release("7.6", "2030-01-25"), release("7.2", "2026-09-30"), release("7.0", "2025-09-30")]
ROUTEROS = [release("7.25", None, "7.25.3"), release("7.24", None, "7.24.8"),
            release("7.23", "2026-08-17", "7.23.8")]  # fmt: skip
WINDOWS = [release("2025", "2034-11-14"), release("2016", "2027-01-12"),
           release("2012-r2", "2023-10-10")]  # fmt: skip


def exploited(cve, maker, product, added, about="", ransomware="Unknown"):
    return {
        "cveID": cve,
        "vendorProject": maker,
        "product": product,
        "dateAdded": added,
        "shortDescription": about,
        "knownRansomwareCampaignUse": ransomware,
    }


KEV = [
    exploited("CVE-2026-0001", "Fortinet", "FortiOS", "2026-07-27", "FortiOS has a flaw", "Known"),
    exploited("CVE-2026-0002", "Fortinet", "Multiple Products", "2026-10-16", "FortiOS, FortiWeb"),
    exploited("CVE-2026-0003", "Fortinet", "FortiMail", "2026-10-01", "FortiMail only"),
    exploited("CVE-2024-0004", "Fortinet", "FortiOS", "2024-02-09", "old one"),
    exploited("CVE-2026-0005", "Other", "Thing", "2026-10-01"),
]


def kev(rows=KEV):
    return feeds.read_kev({"vulnerabilities": rows})


def cycles(releases):
    return feeds.read_cycles({"result": {"releases": releases}})


class ProductTests(SimpleTestCase):
    def product(self, **values):
        return products.of_device(Device(**({"kind": "other"} | values)))

    def test_recognise(self):
        for key, values in (
            ("fortios", {"vendor": "Fortinet", "model": "60F", "kind": "firewall"}),
            ("fortios", {"vendor": "Fortinet", "model": "FortiGate 60F"}),
            ("routeros", {"vendor": "MikroTik", "model": "CCR2004"}),
            ("ios-xe", {"vendor": "Cisco", "model": "C9300", "firmware": "IOS-XE 17.12.4"}),
            ("ios", {"vendor": "Cisco", "model": "2960X", "firmware": "IOS 15.2(7)E"}),
            ("esxi", {"vendor": "Dell", "model": "R740", "firmware": "ESXi 8.0.3"}),
            ("windows", {"vendor": "Dell", "firmware": "Windows Server 2019"}),
            ("ubuntu", {"vendor": "Dell", "firmware": "Ubuntu 24.04.5"}),
            ("dsm", {"vendor": "Synology", "model": "DS923+", "firmware": "DSM 7.2"}),
            ("proxmox", {"vendor": "Proxmox", "model": "VE", "firmware": "8.4.1"}),
            ("proxmox", {"vendor": "Dell", "model": "R740", "firmware": "Proxmox VE 9"}),
            ("proxmox-backup", {"vendor": "Proxmox", "model": "Proxmox Backup Server"}),
            ("proxmox-backup", {"vendor": "Proxmox", "model": "PBS", "firmware": "3.2"}),
        ):
            with self.subTest(values=values):
                self.assertEqual(self.product(**values).key, key)
        self.assertIsNone(self.product(vendor="Fortinet", model="FortiSwitch 124F", kind="switch"))
        self.assertIsNone(self.product(vendor="Cisco", model="CBS350"))
        self.assertIsNone(self.product(vendor="Proxmox", model="Mail Gateway"))

    def cycle(self, releases, **values):
        device = Device(**({"kind": "other"} | values))
        found = products.cycle_of(products.of_device(device), device, cycles(releases))
        return found and found["name"]

    def test_version(self):
        for firmware, name in (
            ("7.2.8", "7.2"),
            ("v7.2.8 build1639", "7.2"),
            ("FortiOS 7.6", "7.6"),
            ("", None),
            ("17.2", None),
            ("mới nhất", None),
        ):
            with self.subTest(firmware=firmware):
                found = self.cycle(FORTIOS, vendor="FortiGate", firmware=firmware)
                self.assertEqual(found, name)
        for text, name in (("Windows Server 2012 R2", "2012-r2"), ("Windows Server 2016", "2016")):
            self.assertEqual(self.cycle(WINDOWS, firmware=text), name)
            self.assertEqual(self.cycle(WINDOWS, model=text), name)

    def test_newer_patch(self):
        for firmware, latest in (
            ("7.24.3", "7.24.8"),
            ("7.24", "7.24.8"),
            ("7.24.8", ""),
            ("7.24.10", ""),
            ("RouterOS 7.24.3 (stable)", "7.24.8"),
            ("7.24rc1", ""),
        ):
            with self.subTest(firmware=firmware):
                device = Device(vendor="MikroTik", firmware=firmware)
                product = products.of_device(device)
                cycle = cycles(ROUTEROS)[1]
                self.assertEqual(products.newer_patch(product, device, cycle), latest)


class FeedTests(TestCase):
    def fetch(self, answers, now=None):
        """answers: địa chỉ chứa chữ nào thì trả về nội dung, lỗi nào."""

        def fake(request, timeout):
            self.called.append(request)
            for part, answer in answers.items():
                if part in request.full_url:
                    if isinstance(answer, Exception):
                        raise answer
                    raw = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                    return BytesIO(raw)
            raise URLError("không có")

        self.called = []
        with mock.patch("security.feeds.urlopen", side_effect=fake):
            return feeds.fetch_next(now or moment())

    def test_one_list_each_turn(self):
        self.assertEqual(self.fetch({"cisa.gov": {"vulnerabilities": KEV}}), "kev")
        self.assertEqual(len(self.called), 1)
        feed = Feed.objects.get(name="kev")
        self.assertEqual(
            [row["cve"] for row in feed.data], ["CVE-2026-0001", "CVE-2026-0002", "CVE-2024-0004"]
        )
        self.assertEqual(self.fetch({"fortios": {"result": {"releases": FORTIOS}}}), "fortios")
        self.assertEqual(Feed.objects.get(name="fortios").data[1]["end"], "2026-09-30")

    def test_redirect_stays_on_the_same_site(self):
        request = Request("https://endoflife.date/api/v1/products/fortios/")
        follow = feeds.SameSite().redirect_request
        for url in ("http://openbao:8200/", "http://endoflife.date/x", "https://10.0.0.1/"):
            with self.subTest(url):
                self.assertIsNone(follow(request, None, 302, "", {}, url))
        same = follow(request, None, 302, "", {}, "https://endoflife.date/khac")
        self.assertEqual(same.full_url, "https://endoflife.date/khac")

    def test_request_says_nothing_about_the_company(self):
        Device.objects.create(
            name="FW-BI-MAT", kind="firewall", vendor="Fortinet", site=self.make_site()
        )
        asked = []
        for _ in feeds.NAMES:
            self.fetch({})
            asked += self.called
        addresses = [request.full_url for request in asked]
        self.assertEqual(
            addresses,
            [*feeds.KEV_URLS, *(feeds.CYCLE_URL.format(name) for name in feeds.CYCLE_LISTS)],
        )
        for request in asked:
            self.assertIsNone(request.data)
            self.assertEqual(
                dict(request.header_items()),
                {"User-agent": "EveSystem", "Accept": "application/json"},
            )

    @staticmethod
    def make_site():
        from inventory.models import Site

        return Site.objects.create(name="Trụ sở")

    def test_mirror_when_cisa_is_down(self):
        answers = {
            "cisa.gov": HTTPError("x", 403, "", {}, None),
            "cisagov": {"vulnerabilities": KEV},
        }
        self.fetch(answers)
        self.assertEqual(len(Feed.objects.get(name="kev").data), 3)

    def test_failure_keeps_old_data_and_waits(self):
        old = moment() - timedelta(days=2)
        Feed.objects.create(name="kev", data=kev(), fetched_at=old, tried_at=old)
        for bad in (b"<html>", {"vulnerabilities": []}, {"x": 1}, [1], {"vulnerabilities": [1]}):
            with self.subTest(bad=bad):
                Feed.objects.update(tried_at=old)
                self.assertEqual(self.fetch({"cisa": bad}), "kev")
                feed = Feed.objects.get(name="kev")
                self.assertEqual((len(feed.data), feed.fetched_at), (3, old))
                self.assertTrue(feed.error)
        self.assertNotEqual(self.fetch({}, moment() + timedelta(minutes=30)), "kev")
        self.assertEqual(self.fetch({}, moment() + timedelta(minutes=61)), "kev")

    def test_bad_cycles(self):
        for bad in ({}, {"result": {"releases": []}}, {"result": {"releases": [{"name": "7"}]}}):
            with self.subTest(bad=bad), self.assertRaises(feeds.FeedError):
                feeds.read_cycles(bad)


class CompareTests(InventoryTestCase):
    def setUp(self):
        super().setUp()
        for name, data in (
            ("kev", kev()),
            ("fortios", cycles(FORTIOS)),
            ("routeros", cycles(ROUTEROS)),
            ("windows-server", cycles(WINDOWS)),
        ):
            Feed.objects.create(name=name, data=data, fetched_at=moment())
        self.fw = self.add_device(vendor="Fortinet", model="60F", firmware="7.2.8")

    def add_device(self, **extra):
        return super().add_device(**extra)

    def found(self, kind, device=None):
        return Finding.objects.filter(key=f"patch:{kind}:{(device or self.fw).pk}").first()

    def test_fortios_72_is_reported(self):
        compare(moment())
        finding = self.found("eol")
        self.assertEqual(finding.title, "FortiOS 7.2 hết hỗ trợ từ 30/09/2026")
        self.assertEqual((finding.level, finding.state), (Level.HIGH, State.OPEN))
        self.assertEqual(finding.due_on, TODAY + timedelta(days=7))
        # Chạy lại nhiều lần vẫn một dòng, một câu lịch sử.
        compare(moment(hour=10))
        self.assertEqual(finding.events.count(), 1)
        finding.refresh_from_db()
        self.assertEqual(finding.last_seen, moment(hour=10))

    def test_kev(self):
        compare(moment())
        finding = self.found("kev")
        self.assertIn("2 lỗ hổng đang bị khai thác", finding.title)
        self.assertIn("CVE-2026-0002", finding.evidence)
        self.assertIn("CVE-2026-0001, thêm ngày 27/07/2026, đã dùng để tống tiền", finding.evidence)
        self.assertNotIn("CVE-2024-0004", finding.evidence)
        self.assertNotIn("CVE-2026-0003", finding.evidence)

    def test_other_products(self):
        router = self.add_device(name="RT", kind="router", vendor="MikroTik", firmware="7.23.8")
        fresh = self.add_device(name="RT2", kind="router", vendor="MikroTik", firmware="7.24.3")
        server = self.add_device(name="SRV", kind="server", vendor="Dell",
                                 model="R740, Windows Server 2016", firmware="")  # fmt: skip
        compare(moment())
        self.assertEqual(self.found("eol", router).level, Level.MEDIUM)
        self.assertIsNone(self.found("eol", fresh))
        self.assertEqual(self.found("newer", fresh).title, "Có bản vá RouterOS 7.24.8")
        self.assertIn("sắp hết hỗ trợ, ngày 12/01/2027", self.found("eol", server).title)

    def test_fixed_waits_for_a_person(self):
        compare(moment())
        self.fw.firmware = "7.6.4"
        self.fw.save()
        compare(moment(hour=10))
        finding = self.found("eol")
        self.assertEqual(finding.state, State.WAITING)
        # Ghi nhầm firmware rồi sửa lại thì quay về Cần xử lý.
        self.fw.firmware = "7.2.9"
        self.fw.save()
        compare(moment(hour=11))
        finding.refresh_from_db()
        self.assertEqual(finding.state, State.OPEN)

    def test_unreadable_version_changes_nothing(self):
        compare(moment())
        self.fw.firmware = "chưa rõ"
        self.fw.save()
        compare(moment(hour=10))
        self.assertEqual(self.found("eol").state, State.OPEN)
        self.assertIn((self.fw, "Không đọc được phiên bản từ ô Firmware"), unknown_devices())

    def test_another_product_without_its_list_drops_the_old_finding(self):
        compare(moment())
        self.fw.vendor, self.fw.model = "Proxmox", "Proxmox Backup Server"
        self.fw.save()
        compare(moment(hour=10))
        self.assertEqual(self.found("eol").state, State.WAITING)

    def test_missing_lists_change_nothing(self):
        compare(moment())
        Feed.objects.all().delete()
        compare(moment(hour=10))
        self.assertEqual(Finding.objects.filter(state=State.OPEN).count(), 2)

    def test_retired_device(self):
        compare(moment())
        self.fw.is_active = False
        self.fw.save()
        compare(moment(hour=10))
        self.assertEqual(Finding.objects.filter(state=State.WAITING).count(), 2)

    def test_harmless_comes_back_only_with_news(self):
        compare(moment())
        url = f"/bao-mat/{self.found('kev').pk}/dong"
        self.client.post(url, {"reason": "7.2.8 không dính", "ket-qua": "harmless"})
        compare(moment(hour=10))
        self.assertEqual(self.found("kev").state, State.HARMLESS)
        fresh = [*KEV, exploited("CVE-2026-0009", "Fortinet", "FortiOS", "2026-12-24")]
        Feed.objects.filter(name="kev").update(data=kev(fresh))
        compare(moment(hour=11))
        self.assertEqual(self.found("kev").state, State.OPEN)

    def test_claimed_fix_is_checked(self):
        compare(moment())
        for kind, state in (("eol", State.OPEN), ("kev", State.FIXED)):
            url = f"/bao-mat/{self.found(kind).pk}/dong"
            self.client.post(url, {"reason": "Đã nâng", "ket-qua": "fixed"})
            compare(moment(hour=10))
            self.assertEqual(self.found(kind).state, state)


class FindingTests(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.fw = self.add_device()
        report(Source.CONFIG, [self.seen()], Q(), timezone.now())
        self.finding = Finding.objects.get()
        self.url = f"/bao-mat/{self.finding.pk}"

    def seen(self, **extra):
        values = {"key": "config:wan", "level": Level.CRITICAL, "title": "Trang quản trị mở ra WAN"}
        return Seen(**(values | {"device_id": self.fw.pk} | extra))

    def reload(self):
        self.finding.refresh_from_db()
        return self.finding

    def test_uncovered_device_keeps_its_state(self):
        other = self.add_device(name="FW-2")
        report(Source.CONFIG, [], Q(device=other))
        self.assertEqual(self.reload().state, State.OPEN)
        report(Source.SCAN, [], Q())
        self.assertEqual(self.reload().state, State.OPEN)
        report(Source.CONFIG, [], Q(device=self.fw))
        self.assertEqual(self.reload().state, State.WAITING)

    def test_accept_needs_reason_and_date(self):
        page = self.client.post(f"{self.url}/chap-nhan", {"reason": "", "review_on": "2020-01-01"})
        self.assertContains(page, "Ghi lý do")
        self.assertContains(page, "Chọn một ngày sau hôm nay")
        review = timezone.localdate() + timedelta(days=30)
        data = {"reason": "Thay máy vào quý 2", "review_on": review.isoformat()}
        self.client.post(f"{self.url}/chap-nhan", data)
        self.assertEqual(self.reload().state, State.ACCEPTED)
        # Vẫn còn thấy lỗi thì giữ nguyên quyết định, tới ngày xem lại mới quay về.
        report(Source.CONFIG, [self.seen()], Q())
        reopen_expired(review - timedelta(days=1))
        self.assertEqual(self.reload().state, State.ACCEPTED)
        reopen_expired(review)
        self.assertEqual(self.reload().state, State.OPEN)
        self.assertEqual(self.finding.due_on, review)

    def test_task(self):
        response = self.client.post(f"{self.url}/viec")
        task = Task.objects.get()
        self.assertRedirects(response, f"/cong-viec/{task.pk}")
        self.assertEqual((task.device, task.assignee), (self.fw, self.user))
        self.client.post(f"{self.url}/viec")
        self.assertEqual(Task.objects.count(), 1)

    def test_due_close_reopen(self):
        self.client.post(f"{self.url}/han", {"due_on": "2027-02-01"})
        self.assertEqual(self.reload().due_on, date(2027, 2, 1))
        self.assertContains(self.client.post(f"{self.url}/dong", {"reason": ""}), "Ghi lý do")
        self.client.post(f"{self.url}/dong", {"reason": "Đã tắt HTTPS ở WAN"})
        self.assertEqual(self.reload().state, State.FIXED)
        self.client.post(f"{self.url}/chap-nhan", {"reason": "x", "review_on": "2027-02-01"})
        self.assertEqual(self.reload().state, State.FIXED)
        self.client.post(f"{self.url}/mo-lai")
        self.assertEqual(self.reload().state, State.OPEN)
        self.assertEqual(self.finding.events.filter(user=self.user).count(), 3)

    def test_secret_in_evidence_is_hidden(self):
        report(Source.CONFIG, [self.seen(evidence="set password Hoa-Sen-88")], Q())
        page = self.client.get(self.url)
        self.assertNotContains(page, "Hoa-Sen-88")
        self.assertNotIn("Hoa-Sen-88", Entry.objects.get(kind="finding").body)

    def test_list(self):
        report(Source.SCAN, [Seen("scan:x", Level.LOW, "Lạ", place="10.0.0.7")], Q())
        page = self.client.get("/bao-mat")
        self.assertEqual([f.title for f in page.context["page"]], [self.finding.title, "Lạ"])
        for query, count in (("muc=low", 1), ("nguon=scan", 1), ("trang-thai=da-dong", 0),
                             ("trang-thai=chap-nhan", 0), ("muc=la", 2)):  # fmt: skip
            page = self.client.get(f"/bao-mat?{query}")
            self.assertEqual(len(page.context["page"]), count, query)
        self.assertContains(self.client.get(self.url), "Phát hiện lần đầu")
        self.client.logout()
        self.assertEqual(self.client.get("/bao-mat").status_code, 302)
