from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.utils import timezone

from diagram.models import BackupCopy, InternetLine, OpenPolicy, ServerRole, ZoneRule
from hardening.models import Check
from inventory.models import Device
from logs import store
from monitor.models import SnmpAccount
from work.models import Task

from .. import score
from ..criteria import BAD, CRITERIA, GOOD, GROUPS, NONE, UNKNOWN
from ..facts import model_pattern
from ..models import LifeEnd, Rulebook, Statement
from .helpers import FAR, AssessTestCase


class ModelTests(AssessTestCase):
    def test_model_in_table_matches_how_people_write_it(self):
        for name, text in (
            ("60F", "FortiGate 60F"),
            ("60F", "FG-60F"),
            ("60F", "FortiGate60F"),
            ("2960-X", "WS-C2960X-24TS-L"),
            ("2960-X", "Catalyst 2960-X"),
            ("2960+", "WS-C2960+24TC-L"),
            ("C1000", "C1000-24T-4G-L"),
            ("60E-POE", "FortiGate 60E-POE"),
        ):
            self.assertTrue(model_pattern(name).search(text), (name, text))
        for name, text in (
            ("60F", "FortiGate 160F"),
            ("60F", "FortiGate 600F"),
            ("2960-X", "WS-C2960XR-24TS"),
            ("2960-S", "WS-C2960SF-24"),
            ("60E", "FortiGate 60F"),
        ):
            self.assertFalse(model_pattern(name).search(text), (name, text))

    def test_every_life_row_has_a_source_and_longer_model_wins(self):
        self.assertGreater(LifeEnd.objects.count(), 50)
        for row in LifeEnd.objects.all():
            row.full_clean()
        self.fw.model = "FortiGate 60E-POE"
        self.fw.save()
        self.assertEqual(self.facts().life[self.fw.pk].model, "60E-POE")

    def test_other_maker_with_same_model_does_not_match(self):
        self.fw.vendor = "MikroTik"
        self.fw.save()
        self.assertNotIn(self.fw.pk, self.facts().life)


class CriteriaTests(AssessTestCase):
    def check(self, key, state, *words):
        found = self.look(key).found
        self.assertEqual(found.state, state, found.text)
        for word in words:
            self.assertIn(word, found.text)
        return found

    def test_every_criterion_is_complete(self):
        groups = {row[0] for row in GROUPS}
        self.assertEqual(len({row.key for row in CRITERIA}), len(CRITERIA))
        self.assertEqual(sum(row[2] for row in GROUPS), 100)
        for row in CRITERIA:
            self.assertIn(row.group, groups)
            self.assertTrue(row.source and row.basis, row.key)
            self.assertEqual(bool(row.valid), bool(row.ask), row.key)

    def test_empty_site_never_passes_anything(self):
        """Chưa khai gì thì không được có mục nào Đạt."""
        results = score.look_all(self.facts(self.branch))
        self.assertEqual([row.key for row in results if row.state == GOOD], [])
        card = score.card(self.facts(self.branch))
        self.assertIsNone(card.points)
        self.assertEqual(card.grade, "Chưa chấm được")

    def test_internet_lines(self):
        self.check("net2", BAD, "Chỉ có FPT của FW-TRUSO, 400 Mbps")
        InternetLine.objects.create(device=self.fw, name="Viettel")
        self.check("net2", GOOD, "Có 2 đường")
        InternetLine.objects.all().delete()
        self.assertIn("Thêm đường Internet", self.check("net2", UNKNOWN).help)

    def test_spare_firewall(self):
        self.assertEqual(self.check("fwha", BAD, "Chỉ có một FW-TRUSO").devices, [self.fw])
        spare = self.add_device("FW-02", vendor="fortinet", model="FortiGate 60F")
        self.check("fwha", BAD, "chưa nối vào mạng")
        self.need.pause = "ngay"
        self.need.save()
        self.check("fwha", GOOD, "nhận việc thay")
        # Cấp độ 3 đòi dự phòng nóng, máy cất trong kho không đủ.
        self.need.rank = 3
        self.need.save()
        self.check("fwha", BAD)
        self.wire(spare, self.core)
        self.check("fwha", GOOD)

    def test_ha_seen_by_monitoring_comes_first(self):
        self.watch(self.fw)
        labels = {"device": self.fw.pk, "part": "ha", "name": "FW-02"}
        self.prometheus.rows = {"eve:hardware:state": [(labels, 0)]}
        self.check("fwha", GOOD, "đồng bộ")
        self.prometheus.rows = {"eve:hardware:state": [(labels, 2)]}
        self.check("fwha", BAD, "không đồng bộ")

    def test_core_and_uplinks(self):
        self.assertEqual(self.check("core", BAD, "SW-CORE hỏng thì 4").devices, [self.core])
        self.assertEqual(self.check("day2", BAD).devices, [self.one, self.two])
        spare = self.add_device("SW-CORE-02", kind="switch")
        for device in (self.fw, self.one, self.two, self.esxi, self.nas):
            self.wire(spare, device)
        self.check("core", GOOD)
        self.add_device("SW-LE", kind="switch")
        self.check("core", UNKNOWN, "SW-LE")
        self.check("day2", UNKNOWN, "SW-LE")

    def test_two_uplinks_pass(self):
        for device in (self.one, self.two):
            self.wire(self.core, device)
        self.check("day2", GOOD)

    def test_ports_need_numbers_from_every_switch(self):
        self.check("cong", UNKNOWN, "140 cổng", "SW-TANG1, SW-TANG2")
        self.watch(self.one, self.two)

        def ports(*devices):
            return [
                ({"__name__": "eve:port:up", "device": device.pk, "port": f"Gi1/0/{number}"}, 1)
                for device in devices
                for number in range(1, 49)
            ]

        self.prometheus.rows = {"eve:port:.+": ports(self.one)}
        self.check("cong", UNKNOWN, "SW-TANG2")
        self.prometheus.rows = {"eve:port:.+": ports(self.one, self.two)}
        self.check("cong", BAD, "(92 máy + 16 camera + 8 AP) × 1,2 = 140", "đang có 96")
        self.need.wired = 40
        self.need.save()
        self.check("cong", GOOD)
        self.need.wired = None
        self.need.save()
        self.check("cong", UNKNOWN, "Phiếu nhu cầu")

    def test_wifi(self):
        self.check("ap", GOOD, "Cần 7 AP")
        self.need.aps = 3
        self.need.save()
        self.check("ap", BAD)
        self.need.aps = 0
        self.need.save()
        self.check("ap", NONE)

    def test_zones(self):
        self.check("vung5", UNKNOWN)
        for name, trust in (("Biên", "outside"), ("Nội bộ", "user"), ("Máy chủ", "core")):
            self.zone(name, trust)
        self.check("vung5", BAD, "DMZ, Wi-Fi khách")
        self.zone("DMZ", "public")
        self.zone("Khách", "guest")
        self.check("vung5", GOOD)
        self.need.rank = 1
        self.need.save()
        self.assertIsNone(self.look("vung5"))

    def test_camera_mixed_with_users(self):
        users = self.subnet("10.1.10.0/24", "Người dùng", 10)
        cameras = self.subnet("10.1.20.0/24", "Camera", 20)
        self.zone("Nội bộ", "user", users.vlan)
        camera = self.add_device("CAM-01", kind="camera")
        self.check("tach", UNKNOWN, "CAM-01")
        camera.mgmt_ip = "10.1.10.9"
        camera.save()
        self.check("tach", BAD, "CAM-01", "VLAN 10")
        camera.mgmt_ip = "10.1.20.9"
        camera.save()
        self.check("tach", GOOD)
        self.assertEqual(cameras.vlan.number, 20)

    def test_management_range(self):
        self.subnet("10.1.99.0/24", "Quản trị", 99)
        for number, device in enumerate((self.core, self.one, self.two), start=1):
            device.mgmt_ip = f"10.1.99.{number}"
            device.save()
        self.check("mgmt", GOOD)
        self.add_device("PRN-01", kind="printer", mgmt_ip="10.1.99.50")
        self.check("mgmt", BAD, "PRN-01")

    def test_rules_between_zones(self):
        first, second = self.zone("Nội bộ", "user"), self.zone("Máy chủ", "core")
        ZoneRule.objects.create(source=first, target=second, services="HTTPS")
        self.check("chieu", UNKNOWN, "1 trên 2 chiều")
        ZoneRule.objects.create(source=second, target=first, is_allowed=False)
        self.check("chieu", UNKNOWN, "chưa khai policy")
        policy = OpenPolicy.objects.create(source=first, target=second, name="LAN-SRV")
        self.check("chieu", GOOD)
        policy.source, policy.target = second, first
        policy.save()
        self.check("chieu", BAD, "LAN-SRV")
        policy.delete()
        Check.objects.create(
            device=self.fw, platform="fortigate", checked_at=timezone.now(),
            results={"policy-mo-het": {"state": "chua-dat", "notes": []}},
        )  # fmt: skip
        self.check("chieu", BAD, "cho phép tất cả")

    def test_database_zone_only_at_rank_three(self):
        self.assertIsNone(self.look("csdl"))
        self.need.rank = 3
        self.need.save()
        self.check("csdl", UNKNOWN)
        sql = self.add_device("SRV-SQL", kind="vm", mgmt_ip="10.1.30.5")
        self.subnet("10.1.30.0/24", "Máy chủ", 30)
        self.check("csdl", GOOD)
        self.erp.mgmt_ip = "10.1.30.6"
        self.erp.save()
        self.assertEqual(self.check("csdl", BAD, "SRV-ERP").devices, [sql])

    def test_end_of_support(self):
        # Ngày trong bảng là ngày cố định nên đặt lại theo hôm nay.
        today = timezone.localdate()
        LifeEnd.objects.filter(model="60E").update(ends_on=today + timedelta(days=4))
        self.assertEqual(self.check("eos", BAD, "FortiGate 60E").devices, [self.fw])
        LifeEnd.objects.filter(model="60E").update(ends_on=FAR)
        LifeEnd.objects.filter(model="C1000").update(ends_on=FAR)
        self.check("eos", UNKNOWN, "ESXI-01, NAS-BACKUP")
        for device in (self.esxi, self.nas):
            device.vendor, device.model = "Dell", "R750"
            device.save()
        LifeEnd.objects.create(
            vendor="Dell", model="R750", ends_on=FAR, source="https://example.com"
        )
        self.check("eos", GOOD)

    def test_busy_device(self):
        self.check("swcu", UNKNOWN)
        self.watch(self.core, self.two)
        rows = [({"device": self.core.pk}, 20), ({"device": self.two.pk}, 81)]
        self.prometheus.rows = {"quantile_over_time": rows}
        self.assertEqual(self.check("swcu", BAD, "SW-TANG2 81%").devices, [self.two])
        self.prometheus.rows = {"quantile_over_time": rows[:1]}
        self.check("swcu", UNKNOWN, "SW-TANG2")
        Rulebook(factors={"cpu": 90}).save()
        self.prometheus.rows = {"quantile_over_time": rows}
        self.check("swcu", GOOD)

    def test_warranty(self):
        self.check("bh", UNKNOWN, "FW-TRUSO, SW-CORE, ESXI-01, NAS-BACKUP")
        Device.objects.update(warranty_until=FAR)
        self.check("bh", GOOD)
        Device.objects.filter(pk=self.nas.pk).update(warranty_until="2020-01-31")
        self.check("bh", BAD, "NAS-BACKUP hết ngày 31/01/2020")

    def test_one_host_and_two_hosts(self):
        self.check("n1", BAD, "2 máy ảo cùng chạy trên ESXI-01")
        other = self.add_device("ESXI-02", kind="server")
        ServerRole.objects.filter(device=self.erp).update(host=other)
        self.check("n1", UNKNOWN, "RAM")
        self.watch(self.esxi, other)
        rows = [({"device": self.esxi.pk}, 40), ({"device": other.pk}, 45)]
        self.prometheus.rows = {"eve:ram:percent": rows}
        self.check("n1", GOOD, "85% RAM")
        self.prometheus.rows = {"eve:ram:percent": [(rows[0][0], 70), rows[1]]}
        self.check("n1", BAD)

    def test_disks_and_raid(self):
        self.watch(self.esxi, self.nas)
        self.check("dl", UNKNOWN)
        disk = {"device": self.esxi.pk, "disk": "datastore1"}
        self.prometheus.rows = {"eve:disk:percent": [(disk, 92)]}
        self.check("dl", BAD, "ESXI-01 ổ datastore1 92%")
        self.prometheus.rows = {"eve:disk:percent": [(disk, 60)]}
        self.check("dl", GOOD)
        raid = [
            ({"device": device.pk, "part": "raid", "name": "RAID 1"}, 0)
            for device in (self.esxi, self.nas)
        ]
        self.prometheus.rows = {"eve:hardware:state": raid[:1]}
        self.check("raid", UNKNOWN, "NAS-BACKUP")
        self.prometheus.rows = {"eve:hardware:state": raid}
        self.check("raid", GOOD)
        broken = {"device": self.nas.pk, "part": "disk", "name": "Disk 3"}
        self.prometheus.rows = {"eve:hardware:state": [*raid, (broken, 2)]}
        self.check("raid", BAD, "NAS-BACKUP: Disk 3")

    def test_domain_controllers(self):
        self.check("dc", BAD, "Chỉ có SRV-DC01")
        second = self.add_device("SRV-DC02", kind="vm")
        role = ServerRole.objects.create(device=second, host=self.esxi, role="DC, DNS")
        self.check("dc", BAD, "cùng chạy trên ESXI-01")
        role.host = self.add_device("ESXI-02", kind="server")
        role.save()
        self.check("dc", GOOD)
        ServerRole.objects.update(role="")
        self.check("dc", UNKNOWN)

    def test_backup(self):
        self.check("nap", GOOD, "NAS-BACKUP")
        self.check("b321", BAD, "nằm ngoài Trụ sở")
        copy = BackupCopy.objects.create(nas=self.nas, name="NAS chi nhánh", is_offsite=False)
        self.check("b321", BAD)
        copy.is_offsite = True
        copy.save()
        self.check("b321", GOOD, "NAS chi nhánh")
        ServerRole.objects.filter(device=self.erp).update(backup_to=None)
        self.check("nap", BAD, "SRV-ERP")
        ServerRole.objects.filter(device=self.erp).update(backup_to=self.esxi)
        self.check("nap", BAD, "backup về ngay máy chủ")

    def test_restore_test_from_task_log(self):
        self.check("thu", UNKNOWN)
        for days, state, text in ((120, BAD, "quá 3 tháng"), (0, GOOD, "Thử khôi phục máy ảo")):
            when = timezone.now() - timedelta(days=days)
            Task.objects.create(
                kind="maintenance", title="Thử khôi phục máy ảo ERP", site=self.hq,
                assignee=self.user, worked_on=timezone.localdate(when), closed_at=when,
            )  # fmt: skip
            self.check("thu", state, text)

    def test_ups_per_rack(self):
        self.assertEqual(self.check("ups", BAD, "RACK-01").devices, [self.esxi, self.fw])
        self.add_device("UPS-01", kind="ups", rack=self.fw.rack)
        self.check("ups", GOOD, "UPS-01")

    def test_heat(self):
        self.check("nhiet", UNKNOWN)
        self.watch(self.fw)
        self.prometheus.rows = {"eve:temperature": [({"device": self.fw.pk, "name": "cpu"}, 56)]}
        self.check("nhiet", GOOD, "56°C ở FW-TRUSO")
        self.prometheus.rows = {"eve:temperature": [({"device": self.fw.pk, "name": "cpu"}, 75)]}
        self.check("nhiet", BAD)

    def test_safe_admin(self):
        self.check("snmp", UNKNOWN)
        account = SnmpAccount.objects.create(name="Đọc", version="2")
        self.watch(self.one, account=account)
        self.check("snmp", BAD, "SW-TANG1 còn dùng SNMP v2c")
        account.version = "3"
        account.save()
        for device in (self.fw, self.core, self.one, self.two):
            Check.objects.create(
                device=device, platform="cisco_ios", checked_at=timezone.now(),
                results={"telnet": {"state": "dat", "notes": []}},
            )  # fmt: skip
        self.check("snmp", GOOD)
        Check.objects.filter(device=self.two).update(
            results={"telnet": {"state": "chua-dat", "notes": []}}
        )
        self.check("snmp", BAD, "SW-TANG2")

    def test_logs(self):
        for number, device in enumerate((self.fw, self.core, self.one, self.two), start=1):
            device.mgmt_ip = f"10.1.99.{number}"
            device.save()
        with mock.patch.object(store, "sources", return_value={"10.1.99.1": (5, None)}):
            self.check("log", BAD, "SW-CORE, SW-TANG1, SW-TANG2")
        everyone = {f"10.1.99.{number}": (5, None) for number in range(1, 5)}
        with mock.patch.object(store, "sources", return_value=everyone):
            self.check("log", GOOD)
        with mock.patch.object(store, "sources", side_effect=store.StoreDown):
            self.check("log", UNKNOWN, "Chưa hỏi được")

    def test_config_lines(self):
        def says(**lines):
            facts = self.facts()
            facts.__dict__["config"] = {
                getattr(self, name).pk: rows for name, rows in lines.items()
            }
            facts.need.rank = 3
            return {row.key: row.state for row in score.look_all(facts)}

        good = ["spanning-tree mode rapid-pvst", "dot1x system-auth-control"]
        found = says(core=good, one=good, two=good)
        self.assertEqual((found["stp"], found["dot1x"]), (GOOD, GOOD))
        found = says(core=good, one=good, two=["no spanning-tree vlan 1-4094"])
        self.assertEqual((found["stp"], found["dot1x"]), (BAD, BAD))
        found = says(core=good, one=good, two=["hostname SW-TANG2"])
        self.assertEqual((found["stp"], found["dot1x"]), (UNKNOWN, BAD))
        found = says(core=good, one=good)
        self.assertEqual((found["stp"], found["dot1x"]), (UNKNOWN, UNKNOWN))


class StatementTests(AssessTestCase):
    def say(self, key="khoa", days=0, **extra):
        values = {"is_good": True, "text": "Đã bật snapshot khoá 14 ngày"} | extra
        on = timezone.localdate() - timedelta(days=days)
        return Statement.objects.create(
            site=self.hq, criterion=key, on=on, user=self.user, **values
        )

    def test_only_answers_what_is_unknown(self):
        row = self.say()
        found = self.look("khoa")
        self.assertEqual(found.state, GOOD)
        self.assertIn("khai ngày", found.found.text)
        self.assertTrue(found.can_say)
        row.is_good = False
        row.save()
        self.assertEqual(self.look("khoa").state, BAD)
        # EveSystem tự thấy là chưa đạt thì lời khai không đổi được.
        self.say("dc")
        self.assertEqual(self.look("dc").state, BAD)
        self.assertFalse(self.look("dc").can_say)

    def test_old_statement_expires(self):
        self.say(days=400)
        found = self.look("khoa")
        self.assertEqual(found.state, UNKNOWN)
        self.assertIn("quá hạn", found.found.text)

    def test_criterion_without_statement_ignores_it(self):
        self.say("net2")
        self.assertEqual(self.look("net2").state, BAD)


def result(key, state, weight=1, group="kien", must=False):
    criterion = SimpleNamespace(key=key, group=group, weight=weight)
    return SimpleNamespace(key=key, state=state, criterion=criterion, is_must=must)


class ScoreTests(AssessTestCase):
    def card(self, *rows, **more):
        return score.Card(list(rows), {row[0]: row[2] for row in GROUPS}, **more)

    def test_points_by_weight(self):
        card = self.card(
            result("a", GOOD, 3), result("b", BAD, 1), result("c", UNKNOWN, 9),
            result("d", NONE, 9), result("e", BAD, 2, "vung"),
        )  # fmt: skip
        # Kiến trúc 3/4 của 25, phân vùng 0 của 20.
        self.assertEqual(card.points, round(100 * 25 * 0.75 / 45))
        self.assertEqual((card.good, card.bad, card.unknown), (1, 2, 1))
        self.assertEqual(card.coverage, 75)
        self.assertEqual(card.groups[0].total, 3)

    def test_missing_must_have_keeps_the_grade_down(self):
        for state in (BAD, UNKNOWN):
            card = self.card(result("a", GOOD, 30), result("b", state, 1, must=True))
            self.assertGreaterEqual(card.points, 90)
            self.assertEqual(card.grade, "Cần cải thiện")
        done = self.card(result("a", GOOD, 30), result("b", BAD, 1, must=True), solved={"b"})
        self.assertEqual((done.points, done.grade), (100, "Tốt"))

    def test_grades(self):
        for good, grade in ((90, "Tốt"), (75, "Khá"), (50, "Cần cải thiện"), (49, "Rủi ro cao")):
            card = self.card(result("a", GOOD, good), result("b", BAD, 100 - good))
            self.assertEqual((card.points, card.grade), (good, grade))

    def test_admin_turns_off_and_reweighs(self):
        Rulebook(off=["net2"], weights={"kien": 0}).save()
        self.assertIsNone(self.look("net2"))
        self.assertEqual(score.weights(Rulebook.load())["kien"], 0)
