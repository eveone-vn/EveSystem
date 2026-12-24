from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts.tests.helpers import code_for
from audit.models import AuditEvent
from scans import runner
from scans.models import Greenbone, Scan, ScanHost
from security.models import Depth, Finding, Level, ScanExclusion, ScanRange, ScanSettings
from security.models import State as FindingState

from .test_rules import port
from .test_scans import ScanTestCase

State, Deep = Scan.State, ScanHost.Deep
MARK = "ab" * 32


def flaw(oid="1.2.3", severity=7.7, port="443/tcp", **more):
    row = {
        "ip": "10.10.0.5", "oid": oid, "name": "nginx cũ", "port": port, "severity": severity,
        "summary": "Có lỗi", "insight": "", "solution": "Cập nhật", "evidence": "1.18",
        "cves": ["CVE-2021-23017"], "links": ["https://nginx.org/"],
    }  # fmt: skip
    return row | more


class DeepTestCase(ScanTestCase):
    def setUp(self):
        super().setUp()
        self.greenbone = Greenbone(host="10.10.0.20", mark=MARK, username="evesystem")
        self.greenbone.set_password("mat-khau-greenbone")
        self.greenbone.save()
        self.row.depth = Depth.DEEP
        self.row.save()
        self.scanner.deep = {"10.10.0.5": [flaw()]}

    def reload(self, scan):
        return Scan.objects.get(pk=scan.pk)


class DeepTests(DeepTestCase):
    def test_after_quick_scan(self):
        device = self.add_device(mgmt_ip="10.10.0.5")
        self.scanner.deep["10.10.0.5"] += [
            flaw(port="8443/tcp", severity=9.8),
            flaw("4.5", 2.6, "general/tcp", cves=[], links=["javascript:x", "ftp://x/"]),
        ]
        scan = self.finish()
        self.assertEqual([kind for kind, _ in self.scanner.sent], ["find", "look", "deep"])
        self.assertEqual(self.scanner.job["greenbone"], self.greenbone.link)
        self.assertEqual(self.scanner.job["greenbone"]["password"], "mat-khau-greenbone")
        self.assertEqual({host.deep for host in scan.hosts.all()}, {Deep.DONE})
        self.assertEqual(scan.hosts.first().found, 3)
        self.assertEqual(scan.note, "")
        worst = Finding.objects.get(key=f"scan:d{device.pk}:nvt:1.2.3")
        self.assertEqual((worst.level, worst.device), (Level.CRITICAL, device))
        self.assertIn("CVSS 9.8, CVE-2021-23017", worst.why)
        self.assertIn("Cổng 443/tcp", worst.evidence)
        self.assertIn("Cổng 8443/tcp", worst.evidence)
        self.assertEqual(worst.link, "https://nvd.nist.gov/vuln/detail/CVE-2021-23017")
        small = Finding.objects.get(key=f"scan:d{device.pk}:nvt:4.5")
        self.assertEqual((small.level, small.link), (Level.LOW, ""))

    def test_same_flaw_is_not_listed_twice(self):
        nvt = "1.3.6.1.4.1.25623.1.0."
        self.scanner.deep["10.10.0.5"] = [flaw(f"{nvt}108522"), flaw(f"{nvt}117274")]
        self.finish()
        keys = set(Finding.objects.filter(place="10.10.0.5").values_list("key", flat=True))
        self.assertEqual(keys, {"scan:10.10.0.5:telnet", f"scan:10.10.0.5:nvt:{nvt}117274"})

    def test_only_a_deep_scan_says_a_deep_finding_is_gone(self):
        self.add_device(mgmt_ip="10.10.0.5")
        self.finish()
        found = Finding.objects.filter(key__contains=":nvt:")
        self.scanner.deep = {}
        ScanRange.objects.update(depth=Depth.QUICK)
        self.row.refresh_from_db()
        self.finish()
        self.assertEqual(found.get().state, FindingState.OPEN)
        ScanRange.objects.update(depth=Depth.DEEP)
        self.row.refresh_from_db()
        self.finish()
        self.assertEqual(found.get().state, FindingState.WAITING)
        telnet = Finding.objects.get(key__endswith=":telnet")
        self.assertEqual(telnet.state, FindingState.OPEN)

    def test_never_touches_a_host_excluded_meanwhile(self):
        scan = self.start()
        self.tick(2)
        ScanExclusion.objects.create(network="10.10.0.5/32", reason="Dễ treo")
        self.scanner.machines["10.10.0.5"] = [port(23, "telnet")]
        self.tick(4)
        deep = [targets for kind, targets in self.scanner.sent if kind == "deep"]
        self.assertEqual(deep, [["10.10.0.7"]])
        self.assertEqual(self.reload(scan).state, State.DONE)

    def test_stop_waits_for_greenbone(self):
        scan = self.start()
        self.tick(2)
        self.scanner.is_busy = False
        self.tick()
        self.scanner.is_busy = True
        self.tick()
        self.assertEqual((self.reload(scan).job_kind, self.reload(scan).job_percent), ("deep", 40))
        Scan.objects.filter(pk=scan.pk).update(state=State.STOPPING)
        self.scanner.slow = 2
        self.tick(2)
        self.assertEqual(self.reload(scan).state, State.STOPPING)
        self.tick()
        self.assertEqual(self.reload(scan).state, State.STOPPED)
        self.assertEqual(self.scanner.stopped["greenbone"], self.greenbone.link)

    def test_says_when_greenbone_may_still_run(self):
        scan = self.start()
        self.tick(3)
        Scan.objects.filter(pk=scan.pk).update(state=State.STOPPING)
        self.scanner.slow = 1000
        self.tick(runner.MOST_WAITS + 1)
        self.assertEqual(self.reload(scan).state, State.STOPPED)
        self.assertIn("Chưa chắc Greenbone đã dừng", self.reload(scan).note)

    def test_failure_keeps_quick_results(self):
        scan = self.start()
        self.tick(3)
        self.scanner.is_broken = True
        with mock.patch.object(runner, "log"):
            self.tick(8)
        scan = self.reload(scan)
        self.assertEqual(scan.state, State.DONE)
        self.assertEqual(scan.note, "Không quét sâu được 2 máy: nmap hỏng")
        self.assertEqual({host.deep for host in scan.hosts.all()}, {Deep.FAILED})
        self.assertTrue(Finding.objects.filter(key__endswith=":telnet").exists())

    def test_no_greenbone(self):
        Greenbone.objects.all().delete()
        scan = self.finish()
        self.assertIn("chưa nối Greenbone", scan.note)
        self.assertEqual([kind for kind, _ in self.scanner.sent], ["find", "look"])


class GreenbonePageTests(DeepTestCase):
    url = "/bao-mat/quet/greenbone"

    def data(self, **changes):
        shown = ":".join(MARK[i : i + 2] for i in range(0, 64, 2)).upper()
        data = {"host": "10.10.0.20", "port": 9390, "mark": shown, "username": "evesystem"}
        return data | {"password": "moi", "code": code_for(self.device)} | changes

    def test_save_then_check(self):
        Greenbone.objects.all().delete()
        self.assertContains(self.client.get("/bao-mat/quet"), "Nối Greenbone")
        self.assertContains(self.client.post(self.url, self.data(code="000000")), "Mã chưa đúng")
        self.assertFalse(Greenbone.objects.exists())
        self.device.refresh_from_db()
        self.device.throttle_reset()
        page = self.client.post(self.url, self.data(), follow=True)
        self.assertContains(page, "Đang thử")
        row = Greenbone.load()
        self.assertEqual((row.mark, row.link["password"]), (MARK, "moi"))
        self.assertNotIn("moi", row.sealed_password)
        self.assertFalse(AuditEvent.objects.filter(changes__icontains=row.sealed_password).exists())
        self.scanner.checked = {"version": "22.7", "feed": "202610050609"}
        self.tick()
        self.assertContains(self.client.get(f"{self.url}/xem"), "05/10/2026")
        self.scanner.checked = {"error": "Vân tay không khớp"}
        self.assertContains(self.client.post(f"{self.url}/thu"), "Đang thử")
        self.tick()
        self.assertContains(self.client.get(self.url), "Vân tay không khớp")
        self.scanner.checked = {"feed": ""}
        self.client.post(f"{self.url}/thu")
        self.tick()
        self.assertContains(self.client.get(f"{self.url}/xem"), "Đang nạp dữ liệu")

    def test_check_when_scanner_is_down(self):
        self.client.post(f"{self.url}/thu")
        self.scanner.is_down = True
        self.tick()
        self.assertContains(self.client.get(f"{self.url}/xem"), "docker compose ps bo-quet")
        Greenbone.objects.update(asked_at=timezone.now() - timedelta(minutes=5))
        self.assertContains(self.client.get(f"{self.url}/xem"), "docker compose ps canh-bao")

    def test_form_refuses(self):
        for changes, said in (
            ({"host": "8.8.8.8"}, "Chỉ nhận IP nội bộ"),
            ({"port": 0}, "Cổng từ 1 tới 65535"),
            ({"mark": "abc"}, "gồm 64 ký tự"),
            ({"host": "10.10.0.21", "password": ""}, "nhập lại mật khẩu"),
            ({"mark": "cd" * 32, "password": ""}, "nhập lại mật khẩu"),
        ):
            with self.subTest(changes=changes):
                self.assertContains(self.client.post(self.url, self.data(**changes)), said)
        self.greenbone.refresh_from_db()
        self.assertEqual((self.greenbone.host, self.greenbone.mark), ("10.10.0.20", MARK))
        page = self.client.post(self.url, self.data(username="khac", password=""), follow=True)
        self.assertContains(page, "Đã lưu")
        self.assertEqual(Greenbone.load().link["password"], "mat-khau-greenbone")

    def test_remove(self):
        self.client.post(f"{self.url}/bo")
        self.assertFalse(Greenbone.objects.exists())
        self.row.refresh_from_db()
        self.assertEqual(self.row.depth, Depth.QUICK)
        page = self.client.post(
            f"/bao-mat/pham-vi/dai/{self.row.pk}",
            {"network": "10.10.0.0/24", "depth": "deep", "code": code_for(self.device)},
        )
        self.assertContains(page, "Nối Greenbone trước")

    def test_pages_show_deep_progress(self):
        ScanSettings.objects.update(days=list(range(7)), start="00:00", end="23:59:59")
        ScanRange.objects.update(valid_until=timezone.localdate() + timedelta(days=30))
        scan = self.start(timezone.now())
        self.tick(3, timezone.now())
        self.scanner.is_busy = True
        self.tick(1, timezone.now())
        page = self.client.get(f"{scan.get_absolute_url()}/song")
        self.assertContains(page, "Đang quét sâu 10.10.0.5, 10.10.0.7, được 40%")
        self.assertContains(page, 'value="40"')
        self.scanner.is_busy = False
        self.tick(2, timezone.now())
        self.assertContains(self.client.get(scan.get_absolute_url()), "Đã quét sâu", 2)
        self.assertContains(self.client.get("/bao-mat/quet"), "Quét sâu")

    def test_guests_and_methods(self):
        for path in ("thu", "bo"):
            self.assertEqual(self.client.get(f"{self.url}/{path}").status_code, 405)
        self.client.post("/dang-xuat")
        for path in ("", "/xem"):
            self.assertEqual(self.client.get(f"{self.url}{path}").status_code, 302)
