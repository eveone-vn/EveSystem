"""Bàn điều hành: ô tóm tắt, từng khối, phạm vi địa điểm, quyền xem, bố cục."""

import importlib
from datetime import timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from accounts.tests.helpers import AccountTestCase
from alerts.models import Incident, Maintenance
from backups.models import BackupJob, BackupResult, BackupSource
from backups.week import nights
from diagram.models import InternetLine, Link
from internet.models import NetSettings
from inventory.models import Device, Site
from journal.models import Entry
from monitor import dashboards, pathmap
from monitor.desk import Desk, _columns, _vpn, missing
from monitor.models import Dashboard, Monitor
from monitor.templatetags.so_lieu import bps
from security.models import Finding
from work.models import Task

from .helpers import FakePrometheus


def watch(name, site, kind="switch", **fields):
    device = Device.objects.create(name=name, kind=kind, site=site, mgmt_ip="10.0.0.1")
    Monitor.objects.create(device=device, **fields)
    return device


def trouble(device, title, level="critical", kind="lost", **fields):
    return Incident.objects.create(
        kind=kind,
        level=level,
        title=title,
        device=device,
        site=device.site,
        started_at=timezone.now(),
        **fields,
    )


class World(TestCase):
    """Trụ sở: tường lửa, core, hai nhánh. Chi nhánh nối về bằng VPN."""

    def setUp(self):
        self.prometheus = FakePrometheus(self)
        self.user = get_user_model().objects.create_superuser("trung")
        self.head = Site.objects.create(name="Trụ sở")
        self.branch = Site.objects.create(name="Chi nhánh")
        self.fw = watch("FW", self.head, "firewall", is_gateway=True)
        self.core = watch("CORE", self.head)
        self.floor = watch("SW-2", self.head)
        self.server = watch("ESXI", self.head, "server")
        self.far = watch("RT", self.branch, "router")
        self.online = {row.pk: 1 for row in Device.objects.all()}
        self.numbers()

    def numbers(self, **more):
        self.prometheus.rows = {
            "probe_success": [({"device": key}, value) for key, value in self.online.items()]
        } | more

    def desk(self, site=None):
        return Desk(self.user, site)

    def tile(self, key, site=None):
        return next(row for row in self.desk(site).tiles() if row.key == key)

    def link(self, a, b, kind="copper", ports=("1", "2")):
        return Link.objects.create(a=a, b=b, a_port=ports[0], b_port=ports[1], kind=kind)


class TileTests(World):
    def test_alert_tile_is_always_first(self):
        self.assertEqual(self.desk().tiles()[0].key, "canh-bao")
        self.assertEqual(self.tile("canh-bao").level, "ok")
        trouble(self.core, "CORE nóng", "warning", "cpu")
        self.assertEqual(self.tile("canh-bao").level, "warning")
        trouble(self.far, "RT mất kết nối")
        tile = self.tile("canh-bao")
        self.assertEqual((tile.value, tile.level), (2, "danger"))
        self.assertEqual(tile.text, "1 Khẩn cấp, 1 Cảnh báo")

    def test_one_site_only(self):
        trouble(self.far, "RT mất kết nối")
        self.assertEqual(self.tile("canh-bao", self.head).value, 0)
        self.assertEqual(self.tile("canh-bao", self.branch).value, 1)
        self.assertEqual(self.tile("mang", self.head).unit, "/ 3 thiết bị")

    def test_lost_device_turns_its_own_tile_red(self):
        self.online[self.floor.pk] = 0
        self.numbers()
        self.assertEqual(self.tile("mang").text, "SW-2 mất kết nối")
        self.assertEqual((self.tile("mang").level, self.tile("may-chu").level), ("danger", "ok"))

    def test_internet_tile_names_what_is_cut(self):
        InternetLine.objects.create(device=self.fw, name="FTTH", port="wan1")
        ports = [({"device": self.fw.pk, "port": "wan1"}, 1)]
        vpn = [({"device": self.fw.pk, "name": "VPN-CN / LAN"}, 0)]
        self.numbers(**{"eve:port:up": ports, "eve:vpn:up": vpn})
        self.assertEqual(self.tile("internet").text, "VPN-CN đang ngắt")
        ports[0] = (ports[0][0], 0)
        self.assertEqual(self.tile("internet").text, "Đường FTTH đang đứt")

    def test_internet_tile_tells_the_delay_of_the_internet_not_of_the_gateway(self):
        """QA-53."""
        address = NetSettings.load().targets[0]
        target = [({"target": address}, 0)], [({"target": address}, 8.4)]
        self.numbers(
            **{
                "eve:latency:ms": [({"device": self.fw.pk}, 0.3)],
                "eve:net:loss_percent": target[0],
                "eve:net:ms": target[1],
            }
        )
        self.assertEqual(self.tile("internet").text, "Internet trả lời 8 ms")
        self.assertEqual(self.tile("internet", self.head).text, "Đang kết nối")

    def test_security_is_for_super_admin_only(self):
        now = timezone.now()
        Finding.objects.create(
            source="scan",
            key="a",
            level="critical",
            title="SMBv1",
            due_on=timezone.localdate(),
            first_seen=now,
            last_seen=now,
        )
        self.assertEqual(self.tile("bao-mat").level, "danger")
        self.assertNotIn("security", missing(self.user))
        self.user = get_user_model().objects.create_user("lan")
        self.assertNotIn("bao-mat", [row.key for row in self.desk().tiles()])
        self.assertLessEqual({"security", "changes", "logs"}, missing(self.user))


class BlockTests(World):
    def test_queue_puts_critical_first_and_counts_the_rest(self):
        for number in range(5):
            trouble(self.core, f"Cảnh báo {number}", "warning", "part", item=str(number))
        trouble(self.far, "RT mất kết nối")
        found = self.desk().queue()
        self.assertEqual((found["rows"][0].title, found["more"]), ("RT mất kết nối", 1))

    def test_queue_shows_the_nearest_maintenance(self):
        now = timezone.now()
        for hours in (5, 2, 40):
            Maintenance.objects.create(
                device=self.core,
                reason=f"Sau {hours} giờ",
                starts_at=now + timedelta(hours=hours),
                ends_at=now + timedelta(hours=hours + 1),
            )
        self.assertEqual(self.desk().queue()["coming"].reason, "Sau 2 giờ")
        self.assertIsNone(self.desk(self.branch).queue()["coming"])

    def test_parts_of_one_device_share_a_line(self):
        rows = [({"device": self.server.pk, "part": "disk", "name": str(n)}, 2) for n in range(3)]
        self.numbers(**{"eve:hardware:state": rows})
        (row,) = self.desk().hardware()["rows"]
        self.assertEqual(len(row["parts"]), 3)

    def test_todo_is_only_mine(self):
        other = get_user_model().objects.create_user("lan")
        today = timezone.localdate()
        for who, back in ((self.user, 1), (self.user, -1), (other, 0)):
            Task.objects.create(
                title="Việc", kind=Task.Kind.values[0], assignee=who, due_on=today - timedelta(back)
            )
        found = self.desk().todo()
        self.assertEqual([row.late for row in found["rows"]], [1])

    def test_change_without_a_reason_is_marked(self):
        now = timezone.now()
        Entry.objects.create(
            device=self.core, began_at=now, ended_at=now, how="truc-tiep", what="Đổi VLAN"
        )
        self.assertEqual(self.desk().changes()["unexplained"], 1)

    def test_days_of_a_backup_job(self):
        source = BackupSource.objects.create(device=self.server, token_hash="x")
        now = timezone.now()
        first = now - timedelta(days=3)
        job = BackupJob.objects.create(source=source, name="A", first_at=first, last_at=now)
        BackupResult.objects.create(source=source, job=job, state="failed", at=first)
        nights([job], timezone.localdate(now))
        looks = [
            row["row"].state if row["row"] else "trống" if row["is_blank"] else "thiếu"
            for row in job.nights
        ]
        self.assertEqual(looks, ["trống"] * 3 + ["failed", "thiếu", "thiếu", "trống"])


class PathTests(World):
    def build(self, site=None):
        return pathmap.build(self.desk(site))

    def nodes(self):
        return {node.name: node for node in self.build().nodes}

    def test_no_links_yet(self):
        self.assertIsNone(self.build())
        self.assertIsNone(self.build(self.branch))

    def test_trouble_behind_a_branch_shows_on_the_branch(self):
        printer = watch("PRN", self.head, "printer")
        self.online[printer.pk] = 0
        self.numbers()
        self.link(self.fw, self.core)
        self.link(self.core, self.floor, ports=("3", "1"))
        self.link(self.core, self.server, ports=("4", "1"))
        self.link(self.floor, printer, ports=("5", "1"))
        nodes = self.nodes()
        self.assertEqual((nodes["SW-2"].level, nodes["SW-2"].text), ("danger", "1 máy sau có lỗi"))
        self.assertEqual((nodes["CORE"].level, nodes["ESXI"].level), ("ok", "ok"))
        self.assertNotIn("PRN", nodes)

    def test_many_branches_keep_the_broken_ones(self):
        self.link(self.fw, self.core)
        rows = [watch(f"AP-{n}", self.head, "wifi") for n in range(7)]
        for number, row in enumerate(rows):
            self.link(self.core, row, ports=(f"g{number}", "eth0"))
        self.online[rows[6].pk] = 0
        self.numbers()
        nodes = self.nodes()
        self.assertIn("AP-6", nodes)
        self.assertIn("4 nhánh khác", nodes)

    def test_a_loop_in_the_wiring_does_not_hang(self):
        self.link(self.fw, self.core)
        self.link(self.core, self.floor, ports=("3", "1"))
        self.link(self.floor, self.fw, ports=("2", "9"))
        self.assertEqual(len(self.build().nodes), 3)

    def test_vpn_uses_whichever_end_has_numbers(self):
        self.link(self.fw, self.far, "vpn", ("CN / LAN", "truso"))
        self.numbers(**{"eve:vpn:up": [({"device": self.far.pk, "name": "truso"}, 0)]})
        self.assertEqual(self.nodes()["Chi nhánh"].text, "VPN đang ngắt")
        self.online[self.far.pk] = 0
        self.numbers(**{"eve:vpn:up": [({"device": self.fw.pk, "name": "CN / LAN"}, 1)]})
        self.assertEqual(self.nodes()["Chi nhánh"].text, "Mất kết nối")


class LayoutTests(SimpleTestCase):
    def test_no_preset_overlaps_or_leaves_the_grid(self):
        for preset in dashboards.PRESETS.values():
            with self.subTest(preset.key):
                spots = [
                    (x + dx, y + dy)
                    for _, x, y, w, h in preset.widgets
                    for dx in range(w)
                    for dy in range(h)
                ]
                self.assertEqual(len(spots), len(set(spots)))
                self.assertLess(max(x for x, _ in spots), dashboards.COLUMNS)
                for kind, _, _, w, h in preset.widgets:
                    self.assertGreaterEqual(w, dashboards.KINDS[kind].least_w)
                    self.assertGreaterEqual(h, dashboards.KINDS[kind].least_h)

    def test_empty_blocks_leave_no_hole(self):
        kinds = ["week", "path", "security", "changes", "logs"]
        for preset in dashboards.PRESETS.values():
            widgets = dashboards.widgets_of(preset)
            for gone in ([], *([kind] for kind in kinds), kinds):
                with self.subTest(preset=preset.key, gone=gone):
                    rows = dashboards.without(widgets, set(gone))
                    self.assertFalse({row["kind"] for row in rows} & set(gone))
                    spots = [
                        (row["x"] + dx, row["y"] + dy)
                        for row in rows
                        for dx in range(row["w"])
                        for dy in range(row["h"])
                    ]
                    self.assertEqual(len(spots), len(set(spots)))
                    tall = 1 + max((y for _, y in spots), default=-1)
                    self.assertEqual(len(spots), tall * dashboards.COLUMNS)

    def test_uneven_layout_only_loses_the_block(self):
        rows = [
            {"id": 1, "kind": "queue", "x": 0, "y": 0, "w": 6, "h": 4},
            {"id": 2, "kind": "week", "x": 6, "y": 0, "w": 6, "h": 6},
            {"id": 3, "kind": "todo", "x": 0, "y": 4, "w": 6, "h": 4},
        ]
        self.assertEqual(dashboards.without(rows, {"week"}), [rows[0], rows[2]])

    def test_small_pieces(self):
        self.assertEqual([_vpn("CN / LAN"), _vpn("vpn-cn")], ["VPN CN", "vpn-cn"])
        self.assertEqual([bps(999_960), bps(1500)], ["1 Mbps", "1,5 Kbps"])
        (row,) = _columns([(None, 10, 4)], 10)
        self.assertEqual((row["warn"], row["bad"]), (6, 4))


class MigrationTests(TestCase):
    def test_old_pages_stay_behind_the_new_ones(self):
        user = get_user_model().objects.create_user("lan")
        old = [{"id": 1, "kind": "cpu", "x": 0, "y": 0, "w": 4, "h": 4}]
        Dashboard.objects.create(owner=user, name="Tổng quan", position=0, widgets=old)
        module = importlib.import_module("monitor.migrations.0007_ban_dieu_hanh")
        module.add(apps, None)
        pages = list(Dashboard.objects.order_by("position"))
        self.assertEqual(
            [page.name for page in pages], ["Bàn điều hành", "Theo sơ đồ", "Tổng quan"]
        )
        self.assertEqual(pages[2].widgets, old)
        for page, key in zip(pages, dashboards.FIRST, strict=False):
            self.assertEqual(page.widgets, dashboards.widgets_of(dashboards.PRESETS[key]))


class PageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        self.sign_in()
        self.site = Site.objects.create(name="Trụ sở")
        self.device = watch("FW", self.site, "firewall", is_gateway=True)

    def test_every_block_opens(self):
        Site.objects.create(name="Kho")
        self.client.post("/tong-quan/them", {"name": "Đủ", "preset": "dieu-hanh"})
        page = Dashboard.objects.get(name="Đủ")
        page.widgets += [
            {"id": 20 + n, "kind": kind, "x": 0, "y": 40 + 4 * n, "w": 4, "h": 4}
            for n, kind in enumerate(("cpu", "ram", "places"))
        ]
        page.save()
        for item in page.widgets:
            if item["kind"] in (dashboards.GATEWAY, "logs"):
                continue
            for query in ("", f"?dia-diem={self.site.pk}"):
                with self.subTest(item["kind"], query=query):
                    url = f"/tong-quan/{page.pk}/o/{item['id']}{query}"
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_unknown_site_shows_every_site(self):
        for wrong in ("999", "a", "-1"):
            answer = self.client.get(f"/tong-quan/so-lieu?dia-diem={wrong}")
            self.assertEqual(answer.status_code, 200)
            self.assertContains(answer, "/ 1 thiết bị")

    def test_unknown_preset(self):
        answer = self.client.post("/tong-quan/them", {"name": "X", "preset": "la"})
        self.assertEqual(answer.status_code, 200)
        self.assertFalse(Dashboard.objects.filter(name="X").exists())
