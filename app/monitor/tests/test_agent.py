import json
import re
import ssl
import subprocess
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
from unittest import mock
from urllib.request import HTTPSHandler, build_opener
from zipfile import ZipFile

from django.test import override_settings

from audit.models import AuditEvent
from monitor import agent, pace, profiles, targets
from monitor.models import AgentAuthority, AgentCertificate, Monitor

from .test_snmp import PING_OK, V2, SnmpTestCase

METRICS = b'windows_os_info{product="Windows Server 2022"} 1\n'


class FakeAgent(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(METRICS)

    def log_message(self, *args):
        pass


class QuietServer(HTTPServer):
    def handle_error(self, request, client_address):
        """Máy không có chứng chỉ bị từ chối là đúng, không in lỗi ra."""


class AgentTestCase(SnmpTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(override_settings(AGENT_CERT_DIR=self.folder, TARGET_DIR=self.folder))
        self.server = self.add_device("SRV-FILE", kind="server", mgmt_ip="127.0.0.1")

    def package(self, **data):
        url = f"/thiet-bi/{self.server.pk}/giam-sat/bo-cai"
        return self.client.post(url, {"eve_ip": "10.0.0.5", "profile": "windows"} | data)

    def unpack(self, page):
        target = self.folder / "cai"
        ZipFile(BytesIO(b"".join(page.streaming_content))).extractall(target)  # noqa: S202 (bộ cài tự tạo)
        return target


class PackageTests(AgentTestCase):
    def test_contents(self):
        page = self.package()
        self.assertIn("evesystem-agent-srv-file.zip", page["Content-Disposition"])
        self.assertIn("no-store", page["Cache-Control"])
        files = self.unpack(page)
        script = (files / "cai-dat.ps1").read_bytes()
        self.assertTrue(script.startswith(b"\xef\xbb\xbf"))
        self.assertIn("$EveIP = '10.0.0.5'", script.decode("utf-8-sig"))
        self.assertNotIn("@@", "".join(p.read_text("utf-8-sig") for p in files.iterdir()))
        # Domain Controller cần thêm script này, thiếu thì bộ cài dừng giữa chừng.
        self.assertIn("kiem-tra-ad.ps1", script.decode("utf-8-sig"))
        self.assertTrue((files / "kiem-tra-ad.ps1").exists())
        issued = AgentCertificate.objects.get()
        self.assertEqual((issued.device, issued.address), (self.server, "127.0.0.1"))
        self.assertTrue(AuditEvent.objects.filter(object_type="bộ cài agent").exists())

    def test_linux(self):
        page = self.package(profile="linux")
        self.assertIn("evesystem-agent-srv-file.tar.gz", page["Content-Disposition"])
        with tarfile.open(fileobj=BytesIO(b"".join(page.streaming_content))) as pack:
            files = {item.name: pack.extractfile(item).read().decode() for item in pack}
            self.assertEqual(pack.getmember("eve-agent/agent.key").mode, 0o600)
        script = files["eve-agent/cai-dat.sh"]
        self.assertTrue(script.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("EVE_IP='10.0.0.5'", script)
        self.assertNotIn("\r", script)
        self.assertNotIn("@@", "".join(files.values()))
        self.assertIn("eve-agent/web-config.yml", files)

    def test_name_cannot_add_a_command(self):
        """Tên thiết bị nằm trong script chạy bằng quyền cao nhất."""
        self.server.name = "SRV\nrm -rf /"
        body = agent.package(self.server, "linux", "10.0.0.5")
        with tarfile.open(fileobj=BytesIO(body)) as pack:
            script = pack.extractfile("eve-agent/cai-dat.sh").read().decode()
        self.assertIn("trên SRV rm -rf /.", script)

    def test_only_kinds_with_an_agent(self):
        page = self.package(profile="synology")
        self.assertRedirects(page, f"/thiet-bi/{self.server.pk}/giam-sat")
        self.assertFalse(AgentCertificate.objects.exists())

    def test_authority_key_never_leaves(self):
        """Lộ một bộ cài thì chỉ lộ khoá của máy đó."""
        files = self.unpack(self.package())
        found = AgentAuthority.objects.get()
        kept = agent.unseal(found.sealed_key, "ca", agent.AGENT_KEY).decode()
        for path in files.iterdir():
            self.assertNotIn(kept, path.read_text("utf-8-sig"))
        self.assertNotIn("PRIVATE KEY", found.sealed_key + found.sealed_client_key)

    def test_bad_address_or_no_address(self):
        self.assertRedirects(
            self.package(eve_ip="10.0.0.5'; calc"), f"/thiet-bi/{self.server.pk}/giam-sat"
        )
        self.server.mgmt_ip = None
        self.server.save()
        self.assertRedirects(self.package(), f"/thiet-bi/{self.server.pk}/sua")
        self.assertFalse(AgentCertificate.objects.exists())

    def test_when_to_install_again(self):
        self.assertIn("Chưa tải", agent.problem(self.server))
        self.package()
        self.assertEqual(agent.problem(self.server), "")
        self.server.mgmt_ip = "10.0.0.8"
        self.server.save()
        self.assertIn("IP quản trị đã đổi", agent.problem(self.server))
        self.package()
        # DJANGO_SECRET_KEY đổi thì không mở được khoá cũ.
        AgentAuthority.objects.update(sealed_key="v1:aGVsbG8gaGVsbG8gaGVsbG8gaGVsbG8=")
        with self.assertLogs("eve.monitor", "WARNING"):
            agent.authority()
        self.assertIn("Chứng chỉ cũ", agent.problem(self.server))


class MutualTlsTests(AgentTestCase):
    """Chạy một máy chủ TLS bằng đúng file trong bộ cài."""

    def serve(self, files):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(files / "agent.crt", files / "agent.key")
        context.load_verify_locations(files / "ca.crt")
        context.verify_mode = ssl.CERT_REQUIRED
        server = QuietServer(("127.0.0.1", 0), FakeAgent)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def read(self, port, context):
        opener = build_opener(HTTPSHandler(context=context))
        with opener.open(f"https://127.0.0.1:{port}/metrics", timeout=5) as answer:
            return answer.read()

    def eve_context(self):
        return ssl.create_default_context(cafile=self.folder / agent.CA)

    def test_only_eve_can_read(self):
        files = self.unpack(self.package())
        self.assertTrue(agent.CertificateFiles().sync())
        self.assertEqual((self.folder / agent.CLIENT_KEY).stat().st_mode & 0o777, 0o600)
        port = self.serve(files)
        with self.assertRaises(OSError):
            self.read(port, self.eve_context())
        # Chứng chỉ của agent khác cũng không được dùng để hỏi.
        other = self.eve_context()
        other.load_cert_chain(files / "agent.crt", files / "agent.key")
        with self.assertRaises(OSError):
            self.read(port, other)
        eve = self.eve_context()
        eve.load_cert_chain(self.folder / agent.CLIENT, self.folder / agent.CLIENT_KEY)
        self.assertEqual(self.read(port, eve), METRICS)

    def test_agent_of_another_address_is_refused(self):
        self.server.mgmt_ip = "10.0.0.8"
        self.server.save()
        files = self.unpack(self.package())
        agent.CertificateFiles().sync()
        port = self.serve(files)
        eve = self.eve_context()
        eve.load_cert_chain(self.folder / agent.CLIENT, self.folder / agent.CLIENT_KEY)
        with self.assertRaisesRegex(OSError, "IP address mismatch"):
            self.read(port, eve)

    def test_openssl_accepts_the_chain(self):
        files = self.unpack(self.package())
        command = ["openssl", "verify", "-x509_strict", "-purpose", "sslserver"]
        done = subprocess.run(  # noqa: S603 (lệnh cố định)
            [*command, "-CAfile", files / "ca.crt", files / "agent.crt"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(done.returncode, 0, done.stderr)


class DeclareAgentTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.server.vendor, self.server.firmware = "Dell", "Windows Server 2022"
        self.server.save()
        self.url = f"/thiet-bi/{self.server.pk}/giam-sat"

    def test_suggested_then_saved(self):
        form = self.client.get(self.url).context["form"]
        self.assertEqual((form["profile"].value(), form["method"].value()), ("windows", "agent"))
        account = self.add_account(V2)
        data = {"profile": "windows", "method": "agent", "spare": account.pk}
        page = self.client.post(self.url, data, follow=True)
        self.assertContains(page, "Windows Server, Agent, bộ SNMP-CU")
        self.assertContains(page, "Chưa tải bộ cài agent")
        built = targets.build()
        self.assertEqual(built[targets.AGENT][0]["targets"], ["127.0.0.1:9182"])
        modules = built[targets.SNMP][0]["labels"]["__param_module"]
        self.assertEqual(modules, "system,ports,host")
        self.assertEqual(built[targets.SNMP_SLOW][0]["labels"]["__param_module"], "storage")

    def test_linux_uses_its_own_port(self):
        self.client.post(self.url, {"profile": "linux", "method": "agent"})
        self.assertEqual(targets.build()[targets.AGENT][0]["targets"], ["127.0.0.1:9100"])

    def test_agent_only_for_servers(self):
        page = self.client.post(self.url, {"profile": "synology", "method": "agent"})
        self.assertContains(page, "Agent chỉ dùng cho Windows Server, Linux")
        self.assertFalse(Monitor.objects.exists())

    def test_guess(self):
        cases = {
            ("MikroTik", "CCR2004", ""): "mikrotik",
            ("Fortinet", "60F", ""): "fortigate",
            ("Dell", "R740", "VMware ESXi 8.0"): "esxi",
            ("Synology", "DS923+", "DSM 7.2"): "synology",
            ("Cisco", "C9300", ""): "cisco",
            ("Ruijie", "RG-S2910", ""): "ruijie",
            ("Ubiquiti", "U6 Pro", ""): "unifi",
            ("HPE", "Aruba 2930F", ""): "aruba",
            ("Dell", "iDRAC9", ""): "idrac",
            ("Dell", "R440", "Ubuntu Server 24.04"): "linux",
            ("HP", "LaserJet", ""): "other",
        }
        for (vendor, model, firmware), wanted in cases.items():
            self.fw.vendor, self.fw.model, self.fw.firmware = vendor, model, firmware
            self.assertEqual(profiles.guess(self.fw), wanted)

    def press(self, body, profile="windows"):
        def answer(url, timeout):
            return BytesIO((body if "module=agent" in url else PING_OK).encode())

        with mock.patch("monitor.trial.urlopen", side_effect=answer):
            return self.client.post(f"{self.url}/thu", {"profile": profile, "method": "agent"})

    def test_try_names_the_thing_to_fix(self):
        cases = {
            "connect: connection refused": "Agent chưa cài hoặc dịch vụ",
            "x509: certificate is valid for 10.0.0.1, not 10.0.0.2": "thuộc IP khác",
            "certificate signed by unknown authority": "không khớp",
            "context deadline exceeded": "cổng 9182",
            "server gave HTTP response to HTTPS client": "không có chứng chỉ",
        }
        for text, shown in cases.items():
            with self.subTest(text):
                page = self.press(f"Logs: {text}\nprobe_success 0\n")
                self.assertContains(page, shown)
        page = self.press("Logs: connection refused\nprobe_success 0\n", "linux")
        self.assertContains(page, "node_exporter")
        self.assertContains(self.press("probe_success 1\n"), "Thử đạt, đọc được số liệu.")


class ProfileFileTests(SnmpTestCase):
    def test_every_module_exists_in_snmp_yml(self):
        """Tên module sai thì thiết bị không có số liệu mà không ai biết."""
        path = Path(__file__).parents[3] / "docker/snmp_exporter/snmp.yml"
        if not path.exists():
            self.skipTest("Image chạy không kèm thư mục docker")
        known = set(re.findall(r"^  (\w+):(?: &\w+| \{<<: .*)?$", path.read_text(), re.MULTILINE))
        for profile in profiles.Profile:
            used = {*profiles.fast(profile), *profiles.slow(profile)}
            self.assertLessEqual(used, known, profile)
            self.assertLessEqual({pace.PATIENT + name for name in used}, known, profile)

    def test_sign_is_read_by_its_module(self):
        path = Path(__file__).parents[3] / "docker/snmp_exporter/snmp.yml"
        if not path.exists():
            self.skipTest("Image chạy không kèm thư mục docker")
        modules = re.split(r"^  (\w+):(?: &\w+)?$", path.read_text(), flags=re.MULTILINE)
        body = dict(zip(modules[1::2], modules[2::2], strict=True))
        for profile, sign in profiles.SIGN.items():
            needed = sign.module.split(",")
            self.assertLessEqual(set(needed), set(profiles.fast(profile)))
            text = "".join(body[name] for name in needed).replace("\n", ",")
            for name in sign.metrics:
                self.assertIn(f"name: {name},", text, profile)

    def test_targets_are_valid_json(self):
        self.assertEqual(json.loads(json.dumps(targets.build()))[targets.AGENT], [])
