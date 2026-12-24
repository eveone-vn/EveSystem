import logging
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from configs.models import ConfigRun
from directory import ask, checks, findings, queue
from directory.models import Check, Controller
from inventory.models import Device
from playbooks.rules import Level, Platform
from playbooks.starter import UNLOCK
from playbooks.tests.test_content import step
from runs import plan
from runs.device import AdLink
from runs.models import Brake, Run
from runs.tests.test_pages import TICKET, PageTestCase
from security.models import Finding
from vault.client import SecretLost

from .fake import PASSWORDS, SETTINGS, FakeDc, person

SENT = {
    "port": 5986,
    "mark": "AB:" * 31 + "AB",
    "read_point": "EveADRead",
    "read_user": SETTINGS["read_user"],
    "read_password": PASSWORDS[SETTINGS["read_user"]],
    "unlock_point": "EveADUnlock",
    "unlock_user": SETTINGS["unlock_user"],
    "unlock_password": PASSWORDS[SETTINGS["unlock_user"]],
}


class DirectoryTestCase(PageTestCase):
    def setUp(self):
        super().setUp()
        self.dc = FakeDc(self)
        self.enterContext(
            mock.patch.object(queue, "_spawn", lambda row: call_command("kiem_tra_ad", str(row.pk)))
        )
        self.server = self.add_device("DC01", kind=Device.Kind.SERVER, mgmt_ip="10.0.0.9")
        self.page = f"/bao-mat/ad/{self.server.pk}"
        self.edit = f"/cong/ad/{self.server.pk}"

    def prove(self, **extra):
        self.assertRedirects(
            self.client.post(self.edit, SENT | extra), self.page, fetch_redirect_response=False
        )
        self.tick()
        return Check.objects.first()

    def check(self, days=90):
        data = {"idle_days": days, "password": SENT["read_password"]}
        self.client.post(f"{self.edit}/kiem-tra", data)
        self.tick()
        return Check.objects.first()

    def assert_no_password(self, *texts):
        """Tìm hai mật khẩu trong mọi bảng của cơ sở dữ liệu, trong kho, trong chữ được đưa vào."""
        with connection.cursor() as cursor:
            for table in connection.introspection.table_names(cursor):
                cursor.execute(f'SELECT t::text FROM "{table}" t')  # noqa: S608
                texts += tuple(row[0] for row in cursor.fetchall())
        kept = repr((self.vault.data, self.vault.tickets))
        for password in PASSWORDS.values():
            for text in (kept, *texts):
                self.assertNotIn(password, text)
                self.assertNotIn(password.encode("unicode_escape").decode(), text)


class ProveTests(DirectoryTestCase):
    def test_saved_only_after_it_works(self):
        self.client.post(self.edit, SENT)
        self.assertFalse(Controller.objects.exists())
        self.tick()
        found = Controller.objects.get()
        self.assertEqual({name: getattr(found, name) for name in SETTINGS}, SETTINGS)
        self.assertEqual(found.computer, "DC01.congty.local")
        page = self.client.get(self.page).content.decode()
        self.assertIn("Không mở khoá được tài khoản quản trị", page)
        self.assertIn("Kiểm tra ngay", page)
        self.assertIn("DC01", self.client.get("/bao-mat/ad").content.decode())
        # Mọi lần đăng nhập đều tới đúng địa chỉ, đúng vân tay.
        self.assertEqual({row[:2] for row in self.dc.logins}, {("10.0.0.9", "ab" * 32)})
        self.assert_no_password(page)

    def test_unlock_account_is_optional(self):
        self.prove(unlock_user="", unlock_password="")
        self.assertEqual(Controller.objects.get().unlock_user, "")
        self.assertNotIn(SETTINGS["unlock_user"], {row[2] for row in self.dc.logins})

    def refused(self, text, **extra):
        check = self.prove(**extra)
        self.assertEqual(check.state, "failed")
        self.assertIn(text, check.note)
        self.assertFalse(Controller.objects.exists())
        self.assertIn(text, self.client.get(self.page).content.decode())
        self.assert_no_password(check.note)

    def test_administrators_are_never_saved(self):
        domain = "S-1-5-21-11-22-33"
        for sid, name in ((f"{domain}-512", "Domain Admins"), ("S-1-5-32-551", "Backup Operators")):
            self.dc.of_person = [f"{domain}-513", sid]
            self.refused(name)
        # Tài khoản đúng nhưng điểm kết nối chạy bằng tài khoản ảo mặc định.
        self.dc.of_person, self.dc.of_session = [f"{domain}-513"], [f"{domain}-512"]
        self.refused("Phiên EveADRead có quyền quản trị")
        self.dc.of_session = []
        self.refused("Không đọc được nhóm quyền")

    def test_loose_endpoints_are_not_saved(self):
        self.dc.is_loose = True
        self.refused("lệnh ngoài danh sách")
        self.dc.is_loose = False
        self.dc.users["krbtgt"] = person("krbtgt")
        self.refused("mở khoá được cả tài khoản quản trị")
        del self.dc.users["krbtgt"]
        with mock.patch.dict(self.dc.open_points, {"Microsoft.PowerShell": SETTINGS["read_user"]}):
            self.refused("PowerShell thường")

    def test_wrong_password_says_so_and_keeps_what_was_typed(self):
        self.refused("không nhận tên đăng nhập hoặc mật khẩu", read_password="sai")
        page = self.client.get(self.edit).content.decode()
        self.assertIn(SENT["mark"], page)
        self.assertIn("svc-eve-adunlock", page)
        self.assertNotIn("sai", page.split("<form", 2)[-1].split('name="read_password"')[1][:80])

    def test_form_rules(self):
        for extra, text in (
            ({"mark": "ab"}, "64 ký tự"),
            ({"read_user": "a b"}, "chữ không dấu"),
            ({"unlock_password": ""}, "Nhập mật khẩu"),
            ({"unlock_user": SENT["read_user"]}, "Phải khác"),
        ):
            page = self.client.post(self.edit, SENT | extra)
            self.assertContains(page, text)
            self.assertNotContains(page, SENT["read_password"])
        self.assertFalse(Check.objects.exists())

    def test_edit_page_guides_and_has_no_place_to_keep_a_password(self):
        page = self.client.get(self.edit).content.decode()
        for text in ("svc-eve-adread", "svc-eve-adunlock", "Domain Admins", "không được lưu"):
            self.assertIn(text, page)
        names = {field.name for field in Controller._meta.get_fields()}
        self.assertFalse([name for name in names if "password" in name or "secret" in name])
        script = b"".join(self.client.get("/bao-mat/ad/script").streaming_content)
        self.assertIn(b"RunAsVirtualAccountGroups", script)

    def test_only_the_super_admin(self):
        self.set_admin(False)
        for url in (self.page, self.edit, f"{self.edit}/kiem-tra"):
            self.assertIn(self.client.get(url).status_code, (302, 403), url)
        self.assertNotIn("Khai báo thêm", self.client.get("/bao-mat/ad").content.decode())

    def test_remove(self):
        self.prove()
        self.client.post(f"{self.page}/go")
        self.assertFalse(Controller.objects.exists())


class ReadTests(DirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.prove()
        old = timezone.now() - timedelta(days=200)
        self.dc.users["cu"] = person("cu", LastLogonDate=old)
        self.dc.users["chua-vao"] = person("chua-vao", LastLogonDate=None, whenCreated=old)
        self.dc.users["moi"] = person("moi", LastLogonDate=None, whenCreated=timezone.now())
        self.dc.users["tat"] = person("tat", LastLogonDate=old, Enabled=False)
        self.dc.users["sep"]["LastLogonDate"] = old
        for name in ("svc-eve-adread", "nguyen.van.a", "Administrator"):
            self.dc.users[name]["LastLogonDate"] = timezone.now()

    def test_report(self):
        self.dc.sync = [
            {
                "Partner": "CN=NTDS Settings,CN=DC02,CN=Servers,CN=HN",
                "Partition": "DC=congty,DC=local",
                "LastReplicationSuccess": timezone.now() - timedelta(minutes=5),
                "ConsecutiveReplicationFailures": 0,
                "LastReplicationResult": 0,
            },
            {
                "Partner": "CN=NTDS Settings,CN=DC03,CN=Servers,CN=HCM",
                "Partition": "DC=congty,DC=local",
                "LastReplicationSuccess": timezone.now() - timedelta(days=3),
                "ConsecutiveReplicationFailures": 12,
                "LastReplicationResult": 1722,
            },
        ]
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger("eve").debug("bắt đầu")
            check = self.check()
        self.assertEqual((check.state, check.note), ("done", ""))
        self.assertEqual([r["login"] for r in check.result["idle"]], ["sep", "chua-vao", "cu"])
        self.assertEqual(check.counts, {"idle": 3, "idle_admins": 1, "admins": 2, "sync": 1})
        self.assertEqual(check.result["sync"]["rows"][0]["partner"], "DC03")
        page = self.client.get(self.page).content.decode()
        for text in ("chua-vao", "Tên sep", "DC03", "1722", "Chưa lần nào, tạo"):
            self.assertIn(text, page)
        self.assert_no_password(page, *logs.output)

        # Phát hiện chỉ có số lượng, không có tên người.
        with self.as_role("eve_app"):
            findings.tell_new()
        found = Finding.objects.filter(device=self.server)
        self.assertEqual(found.count(), 3)
        text = " ".join(f"{f.title} {f.why} {f.evidence} {f.fix}" for f in found)
        self.assertNotIn("chua-vao", text)
        self.assertIn("Cần xử lý: 3 mục", self.client.get(self.page).content.decode())

        # Lần sau hết lỗi thì chờ xác nhận, tên người của lần trước được xoá.
        for name in ("cu", "chua-vao", "sep"):
            del self.dc.users[name]
        self.dc.sync = []
        self.check()
        with self.as_role("eve_app"):
            findings.tell_new()
        self.assertEqual(set(found.values_list("state", flat=True)), {"waiting"})
        check.refresh_from_db()
        self.assertEqual((check.result, check.counts["idle"]), ({}, 3))

    def test_sync_that_cannot_be_read_is_not_zero(self):
        self.dc.sync_error = "Access denied"
        self.assertIsNone(self.check().counts["sync"])
        page = self.client.get(self.page).content.decode()
        self.assertIn("Monitor Active Directory Replication", page)

    def ask_only(self):
        self.client.post(
            f"{self.edit}/kiem-tra", {"idle_days": 90, "password": SENT["read_password"]}
        )
        self.dc.logins.clear()
        return Check.objects.first()

    def test_requests_that_must_not_run(self):
        check = self.ask_only()
        # Đổi địa chỉ trong cơ sở dữ liệu để lấy mật khẩu.
        Check.objects.filter(pk=check.pk).update(settings=check.settings | {"address": "10.9.9.9"})
        self.assertIn("chữ ký", self.done().note)
        check = self.ask_only()
        Check.objects.filter(pk=check.pk).update(asked_at=timezone.now() - timedelta(minutes=6))
        self.assertIn("quá lâu", self.done().note)
        self.ask_only()
        Brake.objects.update_or_create(pk=1, defaults={"pulled_at": timezone.now()})
        self.assertIn("dừng khẩn cấp", self.done().note)
        self.assertEqual(self.dc.logins, [])

    def done(self):
        check = Check.objects.get(state="waiting")
        self.tick()
        check.refresh_from_db()
        return check

    def test_password_can_be_taken_only_once(self):
        check = self.ask_only()
        self.assertEqual(ask.take_out(check.token, check.pk), {"read": SENT["read_password"]})
        with self.assertRaises(SecretLost):
            ask.take_out(check.token, check.pk)
        self.assertIn("nhập lại", self.done().note)

    def test_one_at_a_time_and_a_crash_does_not_hang(self):
        self.ask_only()
        page = self.client.post(f"{self.edit}/kiem-tra", {"idle_days": 90, "password": "x"})
        self.assertContains(page, "Lần trước còn đang chạy")
        with mock.patch.object(queue, "_spawn", side_effect=OSError):
            self.assertIn("ngắt giữa chừng", self.done().note)
        self.ask_only()
        with mock.patch.object(checks, "read", side_effect=KeyError("bí mật")):
            self.assertIn("KeyError", self.done().note)
        self.assertEqual(self.check().state, "done")

    def test_page_reloads_itself_when_done(self):
        self.ask_only()
        live = self.client.get(self.page, headers={"HX-Request": "true"})
        self.assertContains(live, "hx-get")
        self.tick()
        live = self.client.get(self.page, headers={"HX-Request": "true"})
        self.assertEqual(live["HX-Refresh"], "true")

    def test_web_cannot_write_controllers(self):
        for statement in (
            "UPDATE directory_controller SET mark = 'x'",
            "UPDATE directory_check SET settings = '{}'",
            "UPDATE directory_check SET result = '{}'",
        ):
            with self.as_role("eve_app"), self.assertRaises(DatabaseError), transaction.atomic():
                connection.cursor().execute(statement)


class UnlockTests(DirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.prove()
        self.enterContext(mock.patch.dict(plan.TESTED, {Platform.AD: "DC giả"}))
        self.enterContext(
            mock.patch("runs.device.open_link", lambda platform, target, is_change: AdLink(target))
        )
        self.version = self.save(UNLOCK)
        self.url = f"/cong/chay/{self.version.playbook_id}"

    def unlock(self, name, password=SENT["unlock_password"]):
        """Xem lệnh, duyệt kèm mật khẩu, bộ chạy lệnh làm."""
        page, data = self.look(self.server, **{"o-ten": name})
        self.assertIn("Mật khẩu của CONGTY\\svc-eve-adunlock", page)
        self.assertIn("Không sao lưu", page)
        data |= TICKET | {"minutes": 30, "code": self.code(), "ad_password": password}
        self.page_after = self.client.post(self.url, data)
        run = Run.objects.first()
        if run:
            self.tick(run)
        return run

    def test_unlock(self):
        run = self.unlock("nguyen.van.a")
        self.assertEqual((run.state, self.states(run)), ("done", ["done"]))
        self.assertFalse(self.dc.users["nguyen.van.a"]["LockedOut"])
        self.assertEqual(run.token, "")
        self.assertFalse(ConfigRun.objects.filter(device=self.server).exists())
        self.assert_no_password(self.client.get(run.get_absolute_url()).content.decode())

    def test_administrators_are_refused(self):
        run = self.unlock("sep")
        self.assertEqual(run.state, "failed")
        self.assertTrue(self.dc.users["sep"]["LockedOut"])
        self.assertNotIn("Unlock-EveADUser", [name for point, name, _ in self.sent])

    def test_builtin_administrator_is_refused_even_past_the_first_step(self):
        """Administrator chưa có adminCount thì bước đọc cho qua, bước gửi lệnh vẫn chặn."""
        run = self.unlock("Administrator")
        self.assertEqual((run.state, self.states(run)), ("failed", ["failed"]))
        self.assertTrue(self.dc.users["Administrator"]["LockedOut"])
        self.assertNotIn("Unlock-EveADUser", [name for point, name, _ in self.sent])

    @property
    def sent(self):
        """Lệnh đã gửi, trừ những lệnh của lần thử kết nối."""
        return [row for row in self.dc.calls if row[2].get("Identity") != "krbtgt"]

    def test_password_is_needed(self):
        self.assertIsNone(self.unlock("nguyen.van.a", password=""))
        self.assertContains(self.page_after, "Nhập mật khẩu")
        self.assertEqual(self.unlock("nguyen.van.a", password="sai").state, "failed")

    def test_locked_until_tested(self):
        del plan.TESTED[Platform.AD]
        self.assertContains(self.client.get(self.url), "Active Directory chưa có hồ sơ thử")

    def test_no_schedule(self):
        version = self.save(
            {
                "name": "Xem",
                "summary": "",
                "inputs": [],
                "steps": [
                    step(
                        platform="ad",
                        command="Get-ADUser -Identity a -Properties adminCount",
                        level="read",
                        undo="",
                    )
                ],
            },
            Level.READ,
        )
        page = self.client.get(f"/chay-lenh/lich/them/{version.playbook_id}")
        self.assertContains(page, "không đặt lịch được")
