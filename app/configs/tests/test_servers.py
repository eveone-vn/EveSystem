"""Đọc Windows Server, ESXi: vân tay chứng chỉ, tài khoản, lỗi."""

import hashlib
import socket
import ssl
import tempfile
import threading
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as Bag
from unittest import mock

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from django.test import SimpleTestCase
from pypsrp.exceptions import AuthenticationError
from pyVmomi import vim

from configs import runner, servers
from configs.devices import Target, read_config
from configs.models import ConfigRun
from connect.models import DeviceAccount
from connect.ssh import SshProblem
from connect.tests.test_accounts import READ, ConnectTestCase
from hardening.models import State
from hardening.tests.samples import SAMPLES
from hardening.tests.test_rules import state
from vault import filekey

P = DeviceAccount.Platform
SECRET = "Mat-khau-doc-2026"


class TlsServer:
    """Máy chủ TLS tự ký, ghi lại mọi thứ nhận được sau khi bắt tay."""

    def __init__(self, test):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "may-chu")])
        now = datetime.now(UTC)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(1)
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .sign(key, hashes.SHA256())
        )
        self.mark = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
        self.heard = b""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        with tempfile.NamedTemporaryFile() as file:
            file.write(cert.public_bytes(serialization.Encoding.PEM))
            file.write(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            file.flush()
            context.load_cert_chain(file.name)
        self.context, self.socket = context, socket.create_server(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]
        test.addCleanup(self.socket.close)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                line, _ = self.socket.accept()
            except OSError:
                return
            try:
                with self.context.wrap_socket(line, server_side=True) as secure:
                    secure.settimeout(3)
                    self.heard += secure.recv(65536)
                    secure.sendall(b"HTTP/1.1 500 Loi\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass


class CertificateTests(SimpleTestCase):
    def setUp(self):
        self.server = TlsServer(self)

    def target(self, platform=P.WINDOWS, **data):
        fields = {
            "name": "sv",
            "platform": platform,
            "address": "127.0.0.1",
            "port": self.server.port,
            "username": "eve-doc",
            "known": None,
            "password": SECRET,
            "mark": self.server.mark,
        }
        return Target(**fields | data)

    def test_wrong_or_missing_mark_sends_nothing(self):
        for platform in (P.WINDOWS, P.ESXI):
            for mark, said in (("", "Chưa ghi vân tay"), ("0" * 64, "Chứng chỉ khác vân tay")):
                with self.subTest(platform=platform, mark=mark):
                    with self.assertRaisesMessage(SshProblem, said) as caught:
                        read_config(self.target(platform, mark=mark))
                    self.assertIn(servers.spaced(self.server.mark), str(caught.exception))
        self.assertEqual(self.server.heard, b"")

    def test_every_winrm_connection_is_pinned(self):
        """Đổi chứng chỉ sau lần kiểm tra đầu thì lần gửi thật vẫn bị chặn."""
        with mock.patch.object(servers, "certificate"):
            with self.assertRaisesMessage(SshProblem, "Chứng chỉ khác vân tay"):
                read_config(self.target(mark="0" * 64))
        self.assertEqual(self.server.heard, b"")

    def test_right_mark_goes_through(self):
        with self.assertRaisesMessage(SshProblem, "WinRM"):
            read_config(self.target())
        self.assertIn(b"POST /wsman", self.server.heard)
        self.assertNotIn(SECRET.encode(), self.server.heard)

    def test_closed_port(self):
        with socket.create_server(("127.0.0.1", 0)) as unused:
            port = unused.getsockname()[1]
        with self.assertRaisesMessage(SshProblem, "Không mở được kết nối mã hoá"):
            read_config(self.target(port=port))


class WindowsTests(SimpleTestCase):
    def test_problems_do_not_leak_details(self):
        for error, said in (
            (AuthenticationError(SECRET), "không nhận tên đăng nhập"),
            (requests.exceptions.ConnectionError(SECRET), "Mất kết nối"),
            (KeyError(SECRET), "Không đọc được qua WinRM"),
        ):
            text = servers._windows_problem(error)
            self.assertIn(said, text)
            self.assertNotIn(SECRET, text)

    def test_script_only_reads(self):
        script = servers.WINDOWS_SCRIPT
        for verb in ("Set-", "New-", "Remove-", "Stop-", "Start-", "Invoke-", "Disable-"):
            self.assertNotIn(verb, script)
        self.assertIn("$saved = 'co'", script)


class EsxiTests(SimpleTestCase):
    def link(self, api="HostAgent", vcenter=None):
        service = [
            Bag(key="TSM-SSH", running=True, policy="on"),
            Bag(key="ntpd", running=True, policy="on"),
            Bag(key="vpxa", running=True, policy="on"),
        ]
        options = {"Security.AccountLockFailures": 5, "Syslog.global.logHost": None}

        def query(name):
            if name not in options:
                raise vim.fault.InvalidName()
            return [Bag(value=options[name])]

        host = Bag(
            summary=Bag(managementServerIp=vcenter),
            config=Bag(
                lockdownMode="lockdownDisabled",
                service=Bag(service=service),
                dateTimeInfo=Bag(ntpConfig=Bag(server=["10.0.0.1"])),
            ),
            configManager=Bag(advancedOption=Bag(QueryOptions=query)),
        )
        content = Bag(
            about=Bag(apiType=api, fullName="VMware ESXi 8.0.3"),
            rootFolder=None,
            viewManager=Bag(CreateContainerView=lambda *_: Bag(view=[host])),
        )
        return Bag(RetrieveContent=lambda: content)

    def test_text_is_ready_for_the_rules(self):
        text = servers._esxi_text(self.link())
        self.assertNotIn("vpxa", text)
        for code, expected in (
            ("ssh-shell", State.BAD),
            ("lockdown", State.NOT_USED),
            ("khoa-khi-sai", State.GOOD),
            ("het-phien", State.UNKNOWN),
            ("nhat-ky-ra-ngoai", State.BAD),
            ("dong-bo-gio", State.GOOD),
            ("slp", State.NOT_USED),
        ):
            with self.subTest(code=code):
                self.assertEqual(state(P.ESXI, text, code), expected)
        managed = servers._esxi_text(self.link(vcenter="10.0.0.5"))
        self.assertEqual(state(P.ESXI, managed, "lockdown"), State.BAD)

    def test_vcenter_is_refused(self):
        with self.assertRaisesMessage(SshProblem, "Đây là vCenter"):
            servers._esxi_text(self.link(api="VirtualCenter"))


class AccountTests(ConnectTestCase):
    def test_server_account_uses_https(self):
        shown = ":".join(["AB"] * 32)
        account = self.add_account(platform="windows", mark=shown, reads_arp="on", port="")
        self.assertEqual((account.protocol, account.port), ("api", 5986))
        self.assertEqual(account.mark, "ab" * 32)
        self.assertFalse(account.reads_arp)
        page = self.client.get(f"/thiet-bi/{self.fw.pk}").content.decode()
        self.assertNotIn("Mở phiên", page)
        self.assertIn("WinRM, vSphere API", page)

    def test_read_goes_from_account_to_result(self):
        """Không cần mở SSH xác nhận khoá trước, vân tay trong tài khoản đi tới chỗ đọc."""
        with tempfile.TemporaryDirectory() as root, self.settings(CONFIG_ROOT=root):
            filekey.forget()
            self.vault.data[filekey.KEY_PATH] = b64encode(b"k" * 32).decode()
            self.add_account(platform="windows", mark="ab" * 32, port="")
            run = ConfigRun.objects.create(device=self.fw, why="tay")
            with (
                mock.patch.object(
                    servers, "read_windows", return_value=SAMPLES[P.WINDOWS][0]
                ) as read,
                ThreadPoolExecutor(1) as pool,
            ):
                runner.work(pool)
        run.refresh_from_db()
        self.assertEqual((run.result, run.error), ("moi", ""))
        target = read.call_args.args[0]
        self.assertEqual((target.mark, target.port, target.known), ("ab" * 32, 5986, None))
        self.assertEqual(self.fw.config_check.count(State.GOOD), 10)

    def test_bad_mark_and_key_are_refused(self):
        for data, field in (({"mark": "abc"}, "mark"), ({"kind": "key"}, "kind")):
            page = self.client.post(f"{self.url}/them", READ | {"platform": "esxi"} | data)
            self.assertIn(field, page.context["form"].errors)
        self.assertFalse(DeviceAccount.objects.exists())

    def test_api_is_not_a_choice(self):
        page = self.client.post(f"{self.url}/them", READ | {"purpose": "admin", "protocol": "api"})
        self.assertIn("protocol", page.context["form"].errors)
