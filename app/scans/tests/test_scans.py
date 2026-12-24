from datetime import time, timedelta
from unittest import mock

from django.utils import timezone

from audit.models import AuditEvent
from brain.models import Document
from inventory.tests.test_devices import InventoryTestCase
from scans import client, runner
from scans.models import Scan, ScanHost, drop_old
from security.models import Finding, ScanExclusion, ScanRange, ScanSettings
from security.models import State as FindingState
from security.scope import Scope
from security.tests.test_scope import SATURDAY, at

from .test_rules import port

State, HostState = Scan.State, ScanHost.State


class FakeScanner:
    """Bộ quét giả: máy nào có trong machines thì đang bật, giá trị là các cổng của nó."""

    def __init__(self, machines):
        self.machines = machines
        self.job, self.sent, self.stops = None, [], 0
        # Quét sâu: IP nào ra lỗi nào, lệnh dừng gần nhất, Greenbone cần mấy nhịp để dừng.
        self.deep, self.stopped, self.slow, self.checked = {}, None, 0, {}
        self.is_down = self.is_busy = self.is_broken = self.is_cut = False

    def call(self, name, wait=0, **data):
        if self.is_down:
            raise client.ScannerDown
        if name == "stop":
            self.stops += 1
            self.stopped = data
            if self.slow:
                self.slow -= 1
                return {"is_running": True}
            self.job = None
            return {}
        if name == "check":
            return self.checked
        if name == "start":
            self.job = data
            self.sent.append((data["kind"], data["targets"]))
            return {"is_started": True}
        if self.job is None or self.job["job"] != data["job"]:
            return {"is_known": False}
        if self.is_busy:
            return {"is_known": True, "is_running": True, "percent": 40}
        if self.is_broken:
            return {"is_known": True, "is_running": False, "hosts": None, "error": "nmap hỏng"}
        if self.job["kind"] == "deep":
            hosts = [{"ip": ip, "results": self.deep.get(ip, [])} for ip in self.job["targets"]]
            return {"is_known": True, "is_running": False, "hosts": hosts, "error": ""}
        hosts = [
            {"ip": ip, "scripts": {}, "is_cut": self.is_cut, "ports": self.machines[ip]}
            for ip in self.job["targets"]
            if ip in self.machines
        ]
        return {"is_known": True, "is_running": False, "hosts": hosts, "error": ""}

    def addresses(self):
        return [ip for _, targets in self.sent for ip in targets]


class ScanTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.letter = Document.objects.create(
            name="dong-y.pdf", file="x", size=1, digest="a" * 64, author=self.user
        )
        self.row = ScanRange.objects.create(
            network="10.10.0.0/24",
            site=self.hq,
            consent=self.letter,
            signed_by="Giám đốc",
            valid_until=SATURDAY + timedelta(days=300),
        )
        ScanSettings.objects.create(pk=1, days=[5], start=time(22), end=time(5))
        ScanExclusion.objects.create(network="10.10.0.9/32", reason="Máy chấm công")
        self.now = at(SATURDAY, 23)
        self.scanner = FakeScanner({"10.10.0.5": [port(23, "telnet")], "10.10.0.7": [port(80)]})
        patch = mock.patch("scans.client.call", self.scanner.call)
        patch.start()
        self.addCleanup(patch.stop)

    def start(self, now=None):
        return runner.enqueue(self.row, self.user, now or self.now)

    def tick(self, times=1, now=None):
        for _ in range(times):
            runner.tick(now or self.now)

    def finish(self, now=None):
        scan = self.start(now)
        self.tick(6, now)
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.DONE)
        return scan


class RunnerTests(ScanTestCase):
    def test_whole_scan(self):
        device = self.add_device(mgmt_ip="10.10.0.5")
        scan = self.finish()
        find, look = self.scanner.sent
        self.assertEqual((find[0], len(find[1])), ("find", 253))
        for never in ("10.10.0.0", "10.10.0.9", "10.10.0.255"):
            self.assertNotIn(never, find[1])
        self.assertEqual(look, ("look", ["10.10.0.5", "10.10.0.7"]))
        known, stranger = scan.hosts.all()
        self.assertEqual((known.device, known.found, known.state), (device, 1, HostState.DONE))
        self.assertIsNone(stranger.device)
        self.assertEqual(
            set(Finding.objects.values_list("key", flat=True)),
            {f"scan:d{device.pk}:telnet", f"scan:la:{self.row.pk}"},
        )
        self.assertIn("10.10.0.7", Finding.objects.get(device=None).evidence)

    def test_gone_waits_for_confirmation(self):
        self.add_device(mgmt_ip="10.10.0.5")
        self.finish()
        found = Finding.objects.exclude(device=None)
        # Máy tắt, máy trả lời dở: chưa biết gì nên không coi là đã sửa.
        machines = self.scanner.machines
        self.scanner.machines = {}
        self.finish()
        self.assertEqual(found.get().state, FindingState.OPEN)
        self.scanner.machines, self.scanner.is_cut = {"10.10.0.5": []}, True
        self.finish()
        self.assertEqual(found.get().state, FindingState.OPEN)
        self.scanner.is_cut = False
        self.finish()
        self.assertEqual(found.get().state, FindingState.OPEN)
        self.scanner.machines = {"10.10.0.5": [port(22)]}
        self.finish()
        self.assertEqual(found.get().state, FindingState.WAITING)
        self.scanner.machines = machines
        self.finish()
        self.assertEqual(found.get().state, FindingState.OPEN)

    def test_stranger_becomes_device(self):
        self.finish()
        self.assertTrue(Finding.objects.filter(key="scan:10.10.0.5:telnet", device=None).exists())
        device = self.add_device(mgmt_ip="10.10.0.5")
        self.finish()
        old = Finding.objects.get(key="scan:10.10.0.5:telnet")
        self.assertEqual(old.state, FindingState.WAITING)
        self.assertTrue(Finding.objects.filter(key=f"scan:d{device.pk}:telnet").exists())

    def test_same_ip_at_two_sites(self):
        self.add_device("SW-CN1", mgmt_ip="10.10.0.5", site=self.branch)
        here = self.add_device("SW-HQ", mgmt_ip="10.10.0.5")
        self.assertEqual(self.finish().hosts.first().device, here)
        self.add_device("SW-HQ2", mgmt_ip="10.10.0.5")
        self.assertIsNone(self.finish().hosts.first().device)

    def test_scope_is_asked_again_while_running(self):
        """Đổi phạm vi giữa chừng thì lượt đang chạy dừng, máy đó không bị giao nữa."""
        scan = self.start()
        self.tick(2)
        self.scanner.is_busy = True
        self.tick()
        self.assertEqual(self.scanner.stops, 0)
        ScanExclusion.objects.create(network="10.10.0.5/32", reason="Dễ treo")
        self.scanner.is_busy = False
        self.tick(2)
        self.assertEqual(self.scanner.stops, 1)
        self.assertEqual(self.scanner.sent[-1], ("look", ["10.10.0.7"]))
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.DONE)
        self.assertEqual(scan.hosts.first().state, HostState.REFUSED)
        self.assertFalse(Finding.objects.filter(key__contains="telnet").exists())

    def test_losing_consent_ends_scan(self):
        for change in (
            lambda: ScanRange.objects.update(is_active=False),
            lambda: ScanRange.objects.update(valid_until=SATURDAY - timedelta(days=1)),
            lambda: ScanRange.objects.update(network="10.10.1.0/24"),
            lambda: ScanRange.objects.all().delete(),
        ):
            scan = self.start()
            self.scanner.is_busy = True
            self.tick()
            sent, stops = len(self.scanner.sent), self.scanner.stops
            change()
            self.tick(2)
            scan.refresh_from_db()
            self.assertEqual(scan.state, State.STOPPED)
            self.assertTrue(scan.note)
            self.assertEqual((len(self.scanner.sent), self.scanner.stops), (sent, stops + 1))
            ScanRange.objects.update(
                is_active=True, network="10.10.0.0/24", valid_until=SATURDAY + timedelta(days=9)
            )

    def test_window_pauses_then_continues(self):
        scan = self.start(at(SATURDAY, 12))
        self.tick(now=at(SATURDAY, 12))
        self.assertEqual(self.scanner.sent, [])
        self.tick(2)
        self.scanner.is_busy = True
        sunday = SATURDAY + timedelta(days=1)
        self.tick(3, at(sunday, 5))
        scan.refresh_from_db()
        self.assertEqual((scan.state, scan.job, self.scanner.stops), (State.RUNNING, "", 1))
        self.scanner.is_busy = False
        self.tick(2, at(SATURDAY + timedelta(days=7), 22))
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.DONE)
        # Dò máy một lần, xem cổng hai lần vì lượt đầu bị cắt.
        self.assertEqual([kind for kind, _ in self.scanner.sent], ["find", "look", "look"])

    def test_too_old_scan_is_dropped(self):
        scan = self.start()
        self.scanner.is_busy = True
        self.tick()
        self.scanner.is_busy = False
        self.tick(now=self.now + timedelta(days=14))
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.STOPPED)

    def test_switch_and_stop(self):
        first, other = self.start(), ScanRange.objects.create(network="10.20.0.0/24")
        ScanRange.objects.filter(pk=other.pk).update(
            consent=self.letter, signed_by="GĐ", valid_until=SATURDAY + timedelta(days=9)
        )
        other.refresh_from_db()
        second = runner.enqueue(other, self.user, self.now)
        self.scanner.is_busy = True
        self.tick(2)
        self.assertEqual(len(self.scanner.sent), 1)
        Scan.objects.filter(pk=first.pk).update(state=State.STOPPING)
        self.tick()
        first.refresh_from_db()
        self.assertEqual((first.state, self.scanner.stops), (State.STOPPED, 1))
        self.assertIn("10.20.0.1", self.scanner.sent[-1][1])
        ScanSettings.objects.update(is_on=False)
        self.tick()
        second.refresh_from_db()
        self.assertEqual((second.state, second.note), (State.STOPPED, "Bộ quét đang tắt"))
        self.row.repeat = "week"
        self.row.save()
        self.tick(2)
        self.assertEqual(len(self.scanner.sent), 2)

    def test_stop_pressed_during_tick_is_not_lost(self):
        scan = self.start()
        real = self.scanner.call

        def press(name, **data):
            Scan.objects.filter(pk=scan.pk).update(state=State.STOPPING)
            return real(name, **data)

        with mock.patch("scans.client.call", press):
            self.tick()
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.STOPPING)
        self.tick()
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.STOPPED)

    def test_scanner_down(self):
        scan = self.start()
        self.scanner.is_down = True
        with mock.patch.object(runner, "log"):
            self.tick(5)
        scan.refresh_from_db()
        self.assertEqual((scan.state, scan.note), (State.RUNNING, runner.DOWN))
        self.scanner.is_down = False
        self.tick(3)
        scan.refresh_from_db()
        self.assertEqual((scan.state, scan.note), (State.DONE, ""))

    def test_broken_rounds(self):
        scan = self.start()
        with mock.patch.object(runner, "log"):
            self.tick(2)
            self.scanner.is_broken = True
            self.tick(5)
            scan.refresh_from_db()
            self.assertEqual({host.state for host in scan.hosts.all()}, {HostState.FAILED})
            self.scanner.is_broken = False
            self.tick(2)
            scan.refresh_from_db()
            self.assertEqual(scan.state, State.DONE)
            self.assertFalse(Finding.objects.filter(key__contains="telnet").exists())
            again = self.start()
            self.scanner.is_broken = True
            self.tick(8)
        again.refresh_from_db()
        self.assertEqual((again.state, again.note), (State.FAILED, "nmap hỏng"))

    def test_scanner_restart(self):
        scan = self.start()
        self.tick()
        self.scanner.job = None
        with mock.patch.object(runner, "log"):
            self.tick(5)
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.DONE)

    def test_wide_range_goes_block_by_block(self):
        self.row.network = "10.10.0.0/22"
        self.row.save()
        ScanExclusion.objects.create(network="10.10.1.0/24", reason="Camera")
        self.finish()
        sizes = [len(targets) for kind, targets in self.scanner.sent if kind == "find"]
        self.assertEqual(sizes, [254, 256, 255])
        self.assertFalse([ip for ip in self.scanner.addresses() if ip.startswith("10.10.1.")])

    def test_monthly_schedule(self):
        def due(now):
            return runner.next_due(Scope.load(), self.row, now)

        self.assertIsNone(due(self.now))
        self.row.repeat = "month"
        self.row.save()
        self.assertEqual(due(at(SATURDAY, 9)), at(SATURDAY, 22))
        self.tick(5)
        self.assertEqual(Scan.objects.count(), 1)
        self.assertIsNone(Scan.objects.get().user)
        # Thứ Bảy đầu tiên của tháng 1/2027.
        first = SATURDAY + timedelta(days=7)
        self.assertEqual(due(self.now), at(first, 22))
        self.tick(5, at(first, 22))
        self.assertEqual(Scan.objects.count(), 2)
        self.assertEqual(due(at(first, 23)), at(SATURDAY + timedelta(days=42), 22))
        self.row.repeat = "week"
        self.assertEqual(due(at(first, 23)), at(SATURDAY + timedelta(days=14), 22))
        # Lần anh bấm tay không làm lỡ lịch.
        self.start(at(first, 23))
        self.assertEqual(due(at(first, 23)), at(SATURDAY + timedelta(days=14), 22))

    def test_drop_old(self):
        scan = self.finish()
        drop_old(self.now + timedelta(days=300))
        self.assertTrue(Scan.objects.filter(pk=scan.pk).exists())
        self.start(self.now - timedelta(days=500))
        drop_old(self.now + timedelta(days=400))
        self.assertEqual(Scan.objects.get().state, State.WAITING)


class PageTests(ScanTestCase):
    def setUp(self):
        super().setUp()
        # Trang xem theo giờ thật nên mở khung giờ cả tuần.
        ScanSettings.objects.update(days=list(range(7)), start=time(0), end=time(23, 59, 59))
        ScanRange.objects.update(valid_until=timezone.localdate() + timedelta(days=30))
        self.now = timezone.now()

    def test_scan_from_button_to_result(self):
        self.add_device(mgmt_ip="10.10.0.5")
        self.add_device("NAS-CU", mgmt_ip="10.10.0.6")
        self.add_device("AP-XA", mgmt_ip="10.99.0.6")
        self.add_device("UPS")
        page = self.client.get("/bao-mat/quet")
        self.assertContains(page, "Dải này chưa quét xong lần nào", 2)
        self.assertContains(page, "Chưa ghi IP quản trị")
        self.assertContains(page, "Nằm ngoài các dải đã khai báo")
        page = self.client.post(f"/bao-mat/quet/dai/{self.row.pk}", follow=True)
        self.assertContains(page, "Dừng quét")
        scan = Scan.objects.get()
        self.assertEqual(scan.user, self.user)
        page = self.client.post(f"/bao-mat/quet/dai/{self.row.pk}", follow=True)
        self.assertContains(page, "đang có lần quét chưa xong")
        self.assertEqual(Scan.objects.count(), 1)
        self.tick()
        page = self.client.get(f"{scan.get_absolute_url()}/song")
        self.assertNotIn("HX-Refresh", page)
        self.assertContains(page, "Đang quét")
        self.tick(4)
        page = self.client.get(f"{scan.get_absolute_url()}/song")
        self.assertEqual(page["HX-Refresh"], "true")
        page = self.client.get(scan.get_absolute_url())
        self.assertContains(page, "Telnet đang mở")
        self.assertContains(page, "Chưa có trong danh mục")
        self.assertNotContains(page, "Dừng quét")
        page = self.client.get("/bao-mat/quet")
        self.assertContains(page, "Không trả lời lần quét ngày")
        self.assertContains(self.client.get("/bao-mat?nguon=scan"), "Telnet đang mở")

    def test_stop_and_switch(self):
        scan = self.start()
        self.client.post(f"{scan.get_absolute_url()}/dung")
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.STOPPING)
        self.tick()
        self.client.post(f"{scan.get_absolute_url()}/dung")
        scan.refresh_from_db()
        self.assertEqual(scan.state, State.STOPPED)
        page = self.client.post("/bao-mat/quet/cong-tac", {"bat": "0"}, follow=True)
        self.assertContains(page, "Bộ quét đang tắt")
        page = self.client.post(f"/bao-mat/quet/dai/{self.row.pk}", follow=True)
        self.assertContains(page, "Chưa quét được dải")
        self.client.post("/bao-mat/quet/cong-tac", {"bat": "1"})
        self.assertTrue(ScanSettings.load().is_on)
        self.assertTrue(AuditEvent.objects.filter(summary__contains="Yêu cầu dừng quét").exists())

    def test_refuses_without_grounds(self):
        for change, said in (
            (lambda: ScanRange.objects.update(consent=None), "Chưa có văn bản đồng ý"),
            (lambda: ScanSettings.objects.all().delete(), "Chưa đặt khung giờ"),
        ):
            change()
            page = self.client.post(f"/bao-mat/quet/dai/{self.row.pk}", follow=True)
            self.assertContains(page, said)
            self.assertFalse(Scan.objects.exists())
            ScanRange.objects.update(consent=self.letter)

    def test_other_methods_and_guests(self):
        scan = self.start()
        for path in ("quet/cong-tac", f"quet/dai/{self.row.pk}", f"quet/{scan.pk}/dung"):
            self.assertEqual(self.client.get(f"/bao-mat/{path}").status_code, 405)
        self.client.post("/dang-xuat")
        for path in ("/bao-mat/quet", scan.get_absolute_url()):
            self.assertEqual(self.client.get(path).status_code, 302)
