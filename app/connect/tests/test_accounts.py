import json
from io import StringIO

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from django.core.management import CommandError, call_command
from django.test import override_settings

from accounts.tests.helpers import PASSWORD, code_for
from alerts.models import Message
from audit.models import AuditEvent
from connect.models import DeviceAccount
from inventory.tests.test_devices import InventoryTestCase
from monitor.models import SnmpAccount
from vault.tests.fake import FakeVault

READ = {
    "purpose": "read",
    "username": "eve-doc",
    "kind": "password",
    "password": 'mat"khau-ê ',
    "port": 22,
}


def ssh_key():
    key = Ed25519PrivateKey.generate()
    return key.private_bytes(Encoding.PEM, PrivateFormat.OpenSSH, NoEncryption()).decode()


class ConnectTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.vault = FakeVault(self)
        self.set_admin(True)
        self.fw = self.add_device(mgmt_ip="10.0.0.1")
        self.url = f"/thiet-bi/{self.fw.pk}/tai-khoan"

    def set_admin(self, value):
        self.user.is_superuser = value
        self.user.save()

    def add_account(self, **data):
        self.client.post(f"{self.url}/them", READ | data)
        return DeviceAccount.objects.latest("changed_at")


class AccountTests(ConnectTestCase):
    def test_password_only_goes_to_the_vault(self):
        account = self.add_account(has_enable="on", enable="mo-khoa")
        self.assertEqual(
            self.vault.data,
            {account.path("password"): READ["password"], account.path("enable"): "mo-khoa"},
        )
        pages = [
            self.client.get(u).content.decode()
            for u in (self.url[:-10], account.get_absolute_url())
        ]
        self.assertIn("Đọc cấu hình: eve-doc", pages[0])
        logs = json.dumps(list(AuditEvent.objects.values("summary", "changes")), ensure_ascii=False)
        rows = json.dumps(list(DeviceAccount.objects.values()), default=str, ensure_ascii=False)
        for text in (*pages, logs, rows):
            self.assertNotIn("khau-ê", text)
            self.assertNotIn("mo-khoa", text)

    def test_edit_keeps_what_is_left_empty_and_drops_what_is_not_used(self):
        account = self.add_account(has_enable="on", enable="mo-khoa")
        self.client.post(account.get_absolute_url(), READ | {"username": "eve2", "password": ""})
        self.assertEqual(self.vault.data, {account.path("password"): READ["password"]})
        key = ssh_key()
        self.client.post(account.get_absolute_url(), READ | {"kind": "key", "key": key})
        self.assertEqual(self.vault.data, {account.path("key"): key})
        self.client.post(account.get_absolute_url(), READ | {"kind": "ask", "password": "x"})
        self.assertEqual(self.vault.data, {})
        account.refresh_from_db()
        self.assertEqual(account.names, [])
        self.assertContains(self.client.get(self.fw.get_absolute_url()), "Hỏi mật khẩu mỗi lần")

    def test_wrong_input_says_what_to_fix(self):
        self.add_account()
        cases = [
            ({}, "đã có tài khoản loại đó"),
            ({"purpose": "admin", "username": "a b"}, "không có dấu cách"),
            ({"purpose": "admin", "password": ""}, "Nhập mật khẩu"),
            ({"purpose": "admin", "kind": "key"}, "Dán khoá riêng SSH"),
            ({"purpose": "admin", "kind": "key", "key": "sai"}, "Không đọc được khoá"),
            ({"purpose": "admin", "has_enable": "on"}, "Nhập enable password"),
        ]
        for data, shown in cases:
            with self.subTest(shown):
                self.assertContains(self.client.post(f"{self.url}/them", READ | data), shown)
        self.assertEqual(DeviceAccount.objects.count(), 1)

    def test_vault_down_changes_nothing(self):
        account = self.add_account()
        self.vault.is_down = True
        page = self.client.post(account.get_absolute_url(), READ | {"username": "moi"})
        self.assertContains(page, "chưa lưu gì")
        page = self.client.post(f"{account.get_absolute_url()}/xoa", follow=True)
        self.assertContains(page, "nên chưa xoá")
        self.assertEqual(DeviceAccount.objects.get().username, "eve-doc")
        self.vault.is_down = False
        self.client.post(f"{account.get_absolute_url()}/xoa")
        self.assertEqual((DeviceAccount.objects.count(), self.vault.data), (0, {}))

    def test_only_super_admin_changes_accounts(self):
        account = self.add_account()
        self.set_admin(False)
        urls = [f"{self.url}/them", account.get_absolute_url(), f"{account.get_absolute_url()}/xoa"]
        for url in urls:
            self.assertEqual(self.client.post(url, READ).status_code, 403)
        page = self.client.get(self.fw.get_absolute_url())
        self.assertContains(page, "eve-doc")
        self.assertNotContains(page, "/tai-khoan/")


class RevealTests(ConnectTestCase):
    def setUp(self):
        super().setUp()
        self.account = self.add_account()
        self.target = f"/cong/tai-khoan/{self.account.pk}/xem"

    def reveal(self, url=None, **data):
        body = {"password": PASSWORD, "code": code_for(self.device)}
        body["reason"] = "Cắm dây console tại chỗ"
        return self.client.post(url or self.target, body | data)

    def revealed(self):
        return AuditEvent.objects.filter(action="reveal")

    def test_needs_reason_password_and_fresh_code_then_is_logged_and_told(self):
        self.assertNotContains(self.client.get(self.target), "khau-ê")
        for data, shown in [
            ({"password": "sai"}, "Mật khẩu chưa đúng"),
            ({"code": "000000"}, "Mã chưa đúng"),
            ({"reason": "bịa"}, "field-error"),
        ]:
            page = self.reveal(**data)
            self.assertNotContains(page, "khau-ê")
            self.assertContains(page, shown)
            self.clear_wait()
        self.assertEqual((self.revealed().count(), self.vault.reads), (0, 0))
        page = self.reveal()
        self.assertContains(page, "khau-ê")
        self.assertContains(page, 'data-hide-after="30"')
        self.assertIn("no-store", page.headers["Cache-Control"])
        self.assertIn("lý do: Cắm dây console tại chỗ", self.revealed().get().summary)
        text = Message.objects.get(kind="security").text
        self.assertIn("eve-doc trên", text)
        self.assertNotIn("khau", text)
        # Mã đã dùng thì không dùng lại được.
        self.assertNotContains(self.reveal(), "khau-ê")

    def test_five_wrong_passwords_lock(self):
        for _ in range(5):
            self.reveal(password="sai")
        self.assertContains(self.reveal(), "Chờ 15 phút")
        self.assertEqual(self.revealed().count(), 0)

    def test_only_super_admin(self):
        self.set_admin(False)
        self.assertEqual(self.client.get(self.target).status_code, 403)
        self.assertEqual(self.reveal().status_code, 403)

    def test_vault_down(self):
        self.vault.is_down = True
        self.assertContains(self.reveal(), "Kho mật khẩu không trả lời")
        self.assertEqual(self.revealed().count(), 0)

    def test_secret_missing_from_the_vault(self):
        self.vault.data.clear()
        self.assertContains(self.reveal(), "Nhập lại mật khẩu")
        self.assertEqual(self.revealed().count(), 0)
        self.assertContains(self.client.get(self.fw.get_absolute_url()), "Không đọc được")

    def test_snmp_account(self):
        snmp = SnmpAccount(name="SNMP-MANG", username="eve")
        for name in ("auth", "priv"):
            snmp.set_secret(name, f"mk-{name}-1")
        snmp.save()
        page = self.reveal(f"/cong/snmp/{snmp.pk}/xem")
        for text in ("mk-auth-1", "mk-priv-1", "eve"):
            self.assertContains(page, text)
        self.assertEqual(self.revealed().count(), 1)

    def test_each_container_only_answers_its_own_pages(self):
        with override_settings(EVE_ROLE="web"):
            self.assertEqual(self.client.get(self.target).status_code, 404)
            self.assertEqual(self.client.get("/thiet-bi").status_code, 200)
        with override_settings(EVE_ROLE="cong"):
            self.assertEqual(self.client.get(self.target).status_code, 200)
            for url in ("/thiet-bi", "/dang-nhap", "/cai-dat", "/congx"):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_restore_check_finds_missing_secrets(self):
        out = StringIO()
        call_command("kiem_tra_kho", stdout=out)
        self.assertIn("1 mục, thiếu 0", out.getvalue())
        self.vault.data.clear()
        with self.assertRaises(CommandError):
            call_command("kiem_tra_kho", stdout=out)
        call_command("kiem_tra_kho", "--danh-dau", stdout=out)
        self.account.refresh_from_db()
        self.assertTrue(self.account.is_lost)
        self.assertNotIn("khau-ê", out.getvalue())
