import json
import tempfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

from django.test import override_settings
from django.utils import timezone

from accounts.seal import seal
from audit.models import AuditEvent
from inventory.tests.test_devices import InventoryTestCase
from monitor import moving, snmp, targets
from monitor.models import SNMP_KEY, Monitor, SnmpAccount
from vault.tests.fake import FakeVault

V3 = {
    "name": "SNMP-MANG",
    "version": "3",
    "username": "eve",
    "auth_protocol": "SHA256",
    "priv_protocol": "AES",
    "auth": 'mat"khau: 1 ',
    "priv": "mat-khau-ê-2",
}
V2 = {
    "name": "SNMP-CU",
    "version": "2",
    "auth_protocol": "SHA256",
    "priv_protocol": "AES",
    "community": "chi-doc",
}


class SnmpTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.vault = FakeVault(self)
        self.fw = self.add_device(mgmt_ip="10.0.0.1")

    def add_account(self, data=V3, **extra):
        page = self.client.post("/cai-dat/snmp/them", data | extra)
        self.assertRedirects(page, "/cai-dat/snmp", fetch_redirect_response=False)
        return SnmpAccount.objects.get(name=(data | extra)["name"])


class RoleTests(SnmpTestCase):
    """Bộ mật khẩu SNMP chỉ được gửi tới nơi Super Admin đã chọn."""

    def test_others_cannot_choose_where_a_password_goes(self):
        account = self.add_account(V2)
        self.set_admin(False, sn=1)
        base = f"/thiet-bi/{self.fw.pk}/giam-sat"
        body = {"profile": "mikrotik", "method": "snmp2", "account2": account.pk}
        for path in (f"{base}/bo-cai", "/cai-dat/snmp/them"):
            self.assertEqual(self.client.post(path, body).status_code, 403, path)
        self.assertContains(self.client.post(base, body), "Chỉ người được gán mật khẩu SNMP")
        self.assertContains(self.client.post(f"{base}/thu", body), "Chọn bộ mật khẩu trước")
        self.assertFalse(Monitor.objects.exists())
        self.assertEqual(self.client.get(f"/cai-dat/snmp/{account.pk}").status_code, 403)
        self.assertEqual(self.client.post(f"/cai-dat/snmp/{account.pk}/xoa").status_code, 403)
        self.assertNotContains(self.client.get("/cai-dat/snmp"), f"/cai-dat/snmp/{account.pk}")

    def test_others_cannot_move_the_address_of_a_device_with_a_password(self):
        account = self.add_account(V2)
        Monitor.objects.create(device=self.fw, account=account, method="snmp2")
        other = self.add_device(name="Máy in", mgmt_ip="10.0.0.9")
        self.set_admin(False)

        def move(device, address):
            body = {"name": device.name, "kind": device.kind, "site": device.site_id}
            self.client.post(f"/thiet-bi/{device.pk}/sua", body | {"mgmt_ip": address})
            device.refresh_from_db()
            return device.mgmt_ip

        self.assertEqual(move(self.fw, "10.0.0.66"), "10.0.0.1")
        self.assertEqual(move(other, "10.0.0.10"), "10.0.0.10")
        self.set_admin(True)
        self.assertEqual(move(self.fw, "10.0.0.2"), "10.0.0.2")


class AccountTests(SnmpTestCase):
    def test_passwords_go_to_the_vault_and_never_show_on_normal_pages(self):
        account = self.add_account()
        self.assertEqual(account.secret("auth"), V3["auth"])
        self.assertEqual(account.secret("priv"), V3["priv"])
        row = json.dumps(list(SnmpAccount.objects.values()), default=str, ensure_ascii=False)
        self.assertNotIn("khau", row)
        for url in ("/cai-dat/snmp", account.get_absolute_url()):
            self.assertNotContains(self.client.get(url), "khau: 1")
        logs = json.dumps(list(AuditEvent.objects.values("summary", "changes")), ensure_ascii=False)
        self.assertNotIn("khau: 1", logs)

    def test_vault_down_saves_and_deletes_nothing(self):
        account = self.add_account()
        self.vault.is_down = True
        page = self.client.post(account.get_absolute_url(), V3 | {"name": "MOI"})
        self.assertContains(page, "Kho mật khẩu chưa sẵn sàng")
        page = self.client.post(f"{account.get_absolute_url()}/xoa", follow=True)
        self.assertContains(page, "nên chưa xoá")
        self.assertEqual(SnmpAccount.objects.get().name, V3["name"])

    def test_empty_password_keeps_the_old_one(self):
        account = self.add_account()
        self.client.post(account.get_absolute_url(), V3 | {"auth": "", "priv": "mat-khau-moi"})
        account.refresh_from_db()
        self.assertEqual(account.secret("auth"), V3["auth"])
        self.assertEqual(account.secret("priv"), "mat-khau-moi")
        event = AuditEvent.objects.filter(action="update").first()
        self.assertEqual(event.changes, {"privacy password": ["(ẩn)", "(ẩn)"]})

    def test_what_snmp_needs_is_checked_before_saving(self):
        page = self.client.post(
            "/cai-dat/snmp/them", V3 | {"username": "", "auth": "ngan", "priv": ""}
        )
        for text in ("Nhập tên người dùng SNMP", "bắt buộc từ 8 ký tự", "Nhập mật khẩu"):
            self.assertContains(page, text)
        self.assertContains(
            self.client.post("/cai-dat/snmp/them", V2 | {"community": ""}), "Nhập community"
        )
        self.add_account()
        page = self.client.post("/cai-dat/snmp/them", V3 | {"name": "snmp-mang"})
        self.assertContains(page, "Tên này đã có")
        self.assertEqual(SnmpAccount.objects.count(), 1)

    def test_changing_version_drops_old_secrets(self):
        account = self.add_account()
        self.client.post(account.get_absolute_url(), V2)
        account.refresh_from_db()
        self.assertEqual((account.username, account.auth_at, account.priv_at), ("", None, None))
        self.assertEqual(self.vault.data, {account.path("community"): "chi-doc"})

    def test_account_in_use_keeps_version_and_cannot_be_deleted(self):
        account = self.add_account()
        Monitor.objects.create(device=self.fw, method="snmp3", account=account)
        self.assertContains(self.client.post(account.get_absolute_url(), V2), "Tạo bộ mới")
        page = self.client.post(f"{account.get_absolute_url()}/xoa", follow=True)
        self.assertContains(page, "chưa xoá được")
        Monitor.objects.all().delete()
        self.client.post(f"{account.get_absolute_url()}/xoa")
        self.assertFalse(SnmpAccount.objects.exists())
        self.assertEqual(self.vault.data, {})


class AuthFileTests(SnmpTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(override_settings(SNMP_SECRET_DIR=self.folder, TARGET_DIR=self.folder))

    def test_written_and_loaded_once_per_change(self):
        account = self.add_account()
        file = snmp.AuthFile()
        with mock.patch("monitor.snmp.urlopen") as opened:
            self.assertTrue(file.sync())
            self.assertFalse(file.sync())
        self.assertEqual((opened.call_count, self.vault.reads), (1, 2))
        path = self.folder / snmp.AUTH_FILE
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        auth = json.loads(path.read_text())["auths"][account.export_name]
        self.assertEqual((auth["password"], auth["priv_password"]), (V3["auth"], V3["priv"]))
        self.assertEqual(auth["security_level"], "authPriv")

    def test_exporter_not_ready_is_retried(self):
        file = snmp.AuthFile()
        with (
            mock.patch("monitor.snmp.urlopen", side_effect=URLError("x")),
            self.assertLogs("eve.monitor", "WARNING"),
        ):
            self.assertFalse(file.sync())
        with mock.patch("monitor.snmp.urlopen"):
            self.assertTrue(file.sync())

    def test_targets_name_the_account_but_never_hold_passwords(self):
        account = self.add_account()
        Monitor.objects.create(device=self.fw, method="snmp3", account=account)
        nas = self.add_device("NAS", mgmt_ip="10.0.0.2")
        Monitor.objects.create(device=nas, method="ping")
        targets.write()
        [entry] = json.loads((self.folder / targets.SNMP).read_text())
        self.assertEqual(entry["labels"]["__param_auth"], account.export_name)
        self.assertEqual(len(json.loads((self.folder / targets.REACH).read_text())), 2)

    def test_vault_down_keeps_the_loaded_passwords(self):
        account = self.add_account()
        file = snmp.AuthFile()
        with mock.patch("monitor.snmp.urlopen"):
            self.assertTrue(file.sync())
            self.add_account(V2)
            self.vault.is_down = True
            with self.assertLogs("eve.monitor", "WARNING"):
                self.assertFalse(file.sync())
        self.assertIn(account.export_name, (self.folder / snmp.AUTH_FILE).read_text())

    def test_secret_missing_from_the_vault_must_be_typed_again(self):
        account = self.add_account()
        self.vault.data.clear()
        with self.assertLogs("eve.monitor", "WARNING"):
            self.assertEqual(json.loads(snmp.auth_text()), {"auths": {}})
        self.assertContains(self.client.get("/cai-dat/snmp"), "Không đọc được, nhập lại mật khẩu")
        page = self.client.post(account.get_absolute_url(), V3 | {"auth": ""})
        self.assertContains(page, "Nhập mật khẩu")
        self.client.post(account.get_absolute_url(), V3)
        auth = json.loads(snmp.auth_text())["auths"][account.export_name]
        self.assertEqual(auth["priv_password"], V3["priv"])


class MovingTests(SnmpTestCase):
    """Mật khẩu SNMP của v0.1.1 nằm trong cơ sở dữ liệu, tự chuyển vào kho sau khi cập nhật."""

    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.account = SnmpAccount(name="CU", version="2")
        self.old = seal(b"cu-1", f"{self.account.pk}:community", SNMP_KEY)
        self.account.sealed_community = self.old
        self.account.save()
        self.path = self.account.path("community")

    def run_at(self, days=0):
        moving.run(self.now + timedelta(days=days))
        self.account.refresh_from_db()

    def test_moved_then_old_copy_dropped_after_seven_days(self):
        self.assertEqual(self.account.secret("community"), "cu-1")
        self.run_at()
        self.assertEqual(self.vault.data, {self.path: "cu-1"})
        self.assertEqual(self.account.community_at, self.now)
        self.vault.is_down = True
        self.assertEqual(self.account.secret("community"), "cu-1")
        with self.assertLogs("eve.monitor", "WARNING"):
            self.run_at(days=8)
        self.vault.is_down = False
        self.run_at(days=6)
        self.assertEqual(self.account.sealed_community, self.old)
        self.run_at(days=8)
        self.assertEqual(self.account.sealed_community, "")
        self.assertEqual(self.account.secret("community"), "cu-1")

    def test_vault_down_is_retried_and_old_copy_never_dropped_blindly(self):
        self.vault.is_down = True
        with self.assertLogs("eve.monitor", "WARNING"):
            self.run_at()
        self.assertIsNone(self.account.community_at)
        self.vault.is_down = False
        self.run_at()
        self.vault.data.clear()
        self.run_at(days=8)
        self.assertEqual(self.account.secret("community"), "cu-1")

    def test_password_typed_at_the_same_moment_wins(self):
        self.vault.data[self.path] = "moi-nhap"
        self.run_at()
        self.assertEqual(self.vault.data[self.path], "moi-nhap")
        self.assertIsNone(self.account.community_at)
        # Lượt sau vẫn chưa ai lưu: kho đang giữ bản thừa từ trước khi khôi phục.
        self.run_at()
        self.assertEqual(self.vault.data[self.path], "cu-1")
        self.assertEqual(self.account.community_at, self.now)

    def test_edit_after_moving_removes_the_old_copy(self):
        self.run_at()
        self.client.post(self.account.get_absolute_url(), V2 | {"name": "CU", "community": "moi"})
        self.account.refresh_from_db()
        self.assertEqual((self.account.sealed_community, self.vault.data[self.path]), ("", "moi"))

    def test_sealed_text_cannot_be_moved_to_another_row(self):
        other = SnmpAccount(name="KHAC", version="2", sealed_community=self.old)
        self.assertTrue(other.is_broken)
        self.assertFalse(self.account.is_broken)


class DeclareTests(SnmpTestCase):
    def url(self, device=None):
        return f"/thiet-bi/{(device or self.fw).pk}/giam-sat"

    def test_turn_on_edit_turn_off(self):
        account = self.add_account()
        self.assertContains(
            self.client.get(self.fw.get_absolute_url()), "Chưa giám sát thiết bị này"
        )
        self.assertContains(self.client.get(self.url()), "Lưu, bật giám sát")
        page = self.client.post(
            self.url(),
            {"profile": "other", "method": "snmp3", "account3": account.pk, "is_gateway": "on"},
            follow=True,
        )
        self.assertContains(page, "SNMPv3, bộ SNMP-MANG")
        self.assertContains(page, "Thiết bị cửa ngõ của Trụ sở")
        self.client.post(self.url(), {"profile": "other", "method": "ping", "account3": account.pk})
        monitor = Monitor.objects.get()
        self.assertEqual(
            (monitor.method, monitor.account, monitor.is_gateway), ("ping", None, False)
        )
        self.client.post(f"{self.url()}/trang-thai", {"giam-sat": "0"})
        self.assertFalse(Monitor.objects.running().exists())
        self.client.post(self.url(), {"profile": "other", "method": "ping"})
        self.assertTrue(Monitor.objects.running().exists())

    def test_wrong_declaration_says_what_to_fix(self):
        old = self.add_account(V2)
        page = self.client.post(self.url(), {"profile": "other", "method": "snmp3"})
        self.assertContains(page, "Chọn bộ mật khẩu")
        page = self.client.post(
            self.url(), {"profile": "other", "method": "snmp3", "account3": old.pk}
        )
        self.assertContains(page, "Bộ mật khẩu này không còn")
        Monitor.objects.create(device=self.add_device("RT", mgmt_ip="10.0.0.9"), is_gateway=True)
        page = self.client.post(
            self.url(), {"profile": "other", "method": "ping", "is_gateway": "on"}
        )
        self.assertContains(page, "đã có thiết bị cửa ngõ là RT")
        self.assertEqual(Monitor.objects.count(), 1)

    def test_adding_account_on_the_way_comes_back_with_it_chosen(self):
        self.assertContains(
            self.client.get(self.url()), f"/cai-dat/snmp/them?thiet-bi={self.fw.pk}"
        )
        page = self.client.post(f"/cai-dat/snmp/them?thiet-bi={self.fw.pk}", V2)
        account = SnmpAccount.objects.get()
        self.assertRedirects(page, f"{self.url()}?bo={account.pk}", fetch_redirect_response=False)
        form = self.client.get(page.url).context["form"]
        self.assertEqual(form["method"].value(), "snmp2")
        self.assertEqual(form["account2"].value(), account.pk)
        self.assertEqual(self.client.get(f"{self.url()}?bo=la").status_code, 200)

    def test_device_without_address(self):
        device = self.add_device("SW-KHONG-IP")
        page = self.client.get(self.url(device), follow=True)
        self.assertContains(page, "Ghi IP quản trị của SW-KHONG-IP trước")


PING_OK = 'probe_icmp_duration_seconds{phase="rtt"} 0.0021\nprobe_success 1\n'
PING_LOST = 'probe_icmp_duration_seconds{phase="rtt"} 0\nprobe_success 0\n'
SNMP_OK = "sysUpTime 12345\n"


class TrialTests(SnmpTestCase):
    def setUp(self):
        super().setUp()
        self.account = self.add_account()

    def press(self, ping, snmp_answer=None, account=None, method="snmp3"):
        def answer(url, timeout):
            body = snmp_answer if ":9116" in url else ping
            if isinstance(body, Exception):
                raise body
            return BytesIO(body.encode())

        account = account or self.account
        with mock.patch("monitor.trial.urlopen", side_effect=answer):
            return self.client.post(
                f"/thiet-bi/{self.fw.pk}/giam-sat/thu",
                {"profile": "other", "method": method, f"account{account.version}": account.pk},
            )

    def error(self, text):
        return HTTPError("x", 500, "x", {}, BytesIO(text.encode()))

    def test_success_saves_nothing(self):
        page = self.press(PING_OK, SNMP_OK)
        self.assertContains(page, "Thử đạt, đọc được số liệu.")
        self.assertContains(page, "Trả lời sau 2 ms")
        self.assertFalse(Monitor.objects.exists())
        self.assertContains(self.press(PING_OK, method="ping"), "Thử đạt, thiết bị trả lời.")

    def test_each_failure_names_the_thing_to_fix(self):
        cases = [
            ("unknown username", "không có tên người dùng của bộ SNMP-MANG"),
            ("incoming packet is not authentic", "thuật toán xác thực của bộ SNMP-MANG chưa"),
            ("request timeout (after 3 retries)", "Cũng có thể sai mật khẩu, thuật toán mã hoá"),
            ("Unknown auth 'bo_1'", "Chờ 15 giây rồi bấm Thử kết nối lần nữa"),
            ("lạ", "không đúng dạng SNMP"),
        ]
        for text, shown in cases:
            with self.subTest(text):
                page = self.press(PING_OK, self.error(text))
                self.assertContains(page, "chưa đọc được số liệu")
                self.assertContains(page, shown)

    def test_no_ping(self):
        page = self.press(PING_LOST, self.error("request timeout"))
        self.assertContains(page, "Chưa kết nối được thiết bị.")
        page = self.press(PING_LOST, SNMP_OK)
        self.assertContains(page, "Cho phép ping từ IP của EveSystem")

    def test_eve_itself_not_ready_is_not_blamed_on_device(self):
        page = self.press(URLError("x"), SNMP_OK)
        self.assertContains(page, "lỗi nằm ở EveSystem")

    def test_account_missing(self):
        page = self.client.post(
            f"/thiet-bi/{self.fw.pk}/giam-sat/thu", {"profile": "other", "method": "snmp3"}
        )
        self.assertContains(page, "Chọn bộ mật khẩu trước khi thử")
