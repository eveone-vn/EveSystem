import json
import socket
import threading
import time
from tempfile import NamedTemporaryFile
from unittest import TestCase, mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from scanner import nmap, tls
from scanner.server import Run, make_server

XML = b"""<?xml version="1.0"?><nmaprun>
<host><status state="up"/><address addr="10.10.0.5" addrtype="ipv4"/><ports>
<port protocol="tcp" portid="443"><state state="open"/>
<service name="http" product="nginx" version="1.26" tunnel="ssl" method="probed"/>
<script id="ssl-cert" output="Not valid after: 2025"><table key="validity">
<elem key="notAfter">2025-01-01T00:00:00</elem></table></script></port>
<port protocol="tcp" portid="23"><state state="open"/><service name="telnet" method="table"/></port>
<port protocol="tcp" portid="80"><state state="filtered"/></port></ports>
<hostscript><script id="smb-protocols" output="x"><table key="dialects"><elem>a</elem>
</table></script></hostscript></host>
<host timedout="true"><status state="up"/><address addr="10.10.0.6" addrtype="ipv4"/></host>
<host><status state="down"/><address addr="10.10.0.7" addrtype="ipv4"/></host></nmaprun>"""


class NmapTests(TestCase):
    def test_only_single_private_addresses(self):
        self.assertEqual(nmap.targets("look", ["10.0.0.1", "10.0.0.1"]), ["10.0.0.1"])
        for bad in (
            ["8.8.8.8"], ["100.64.0.1"], ["169.254.169.254"], ["127.0.0.1"], ["172.32.0.1"],
            ["10.0.0.0/8"], ["10.0.0.1-9"], ["10.0.0.*"], ["-iL"], ["--script=brute"],
            ["10.0.0.1 8.8.8.8"], ["10.0.0.1\n8.8.8.8"], ["scanme.nmap.org"], ["fd00::1"],
            ["010.0.0.1"], ["10.1"], [167772161], [], "10.0.0.1", None,
            [f"10.0.0.{n}" for n in range(1, 6)],
        ):  # fmt: skip
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                nmap.targets("look", bad)

    def test_command_never_attacks(self):
        with NamedTemporaryFile("w") as ports, mock.patch.object(nmap, "PORTS_FILE", ports.name):
            ports.write("22,80\n")
            ports.flush()
            look, find = nmap.command("look"), nmap.command("find")
        self.assertEqual(look[-2:], ["-p", "22,80"])
        for line in (look, find):
            self.assertIn("--unprivileged", line)
            self.assertEqual(line[line.index("--max-rate") + 1], "100")
            self.assertFalse({"-A", "-sC", "-sU", "-O", "--script-args", "-T4", "-T5"} & set(line))
        chosen = look[look.index("--script") + 1]
        for word in ("brute", "dos", "exploit", "intrusive", "vuln,", "all", "*", "/"):
            self.assertNotIn(word, chosen)

    def test_parse(self):
        first, second = nmap.parse(XML)
        self.assertEqual([port["port"] for port in first["ports"]], [443, 23])
        web, old = first["ports"]
        self.assertTrue(web["is_tls"])
        self.assertEqual(
            web["scripts"]["ssl-cert"]["data"]["validity"]["notAfter"], "2025-01-01T00:00:00"
        )
        self.assertEqual((old["service"], old["guess"]), ("", "telnet"))
        self.assertEqual(first["scripts"]["smb-protocols"]["data"], {"dialects": ["a"]})
        self.assertTrue(second["is_cut"])


class TlsTests(TestCase):
    def ask(self, answer):
        """Máy chủ giả trả đúng một đoạn byte cho mỗi kết nối."""
        door = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(door.close)

        def serve():
            for _ in tls.OLD:
                line, _ = door.accept()
                with line:
                    line.recv(2000)
                    line.sendall(answer)

        threading.Thread(target=serve, daemon=True).start()
        return tls.old_versions("127.0.0.1", door.getsockname()[1])

    def test_versions(self):
        chosen = b"\x16\x03\x01\x00\x50\x02\x00\x00\x4c\x03"
        self.assertEqual(self.ask(chosen + b"\x01"), ["TLS 1.0"])
        self.assertEqual(self.ask(chosen + b"\x02"), ["TLS 1.1"])
        # Báo lỗi protocol_version, ngắt ngay, trả lời không phải TLS đều là không nhận.
        for answer in (b"\x15\x03\x01\x00\x02\x02\x46", b"", b"HTTP/1.1 400 Bad"):
            self.assertEqual(self.ask(answer), [])


class ServerTests(TestCase):
    def setUp(self):
        self.start_server("printf ''; sleep 60")

    def start_server(self, script):
        for target, value in (
            ("scanner.nmap.command", lambda kind: ["sh", "-c", script]),
            ("scanner.nmap.parse", lambda text: [{"ip": "10.0.0.1", "ports": []}]),
        ):
            patch = mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.server = make_server(("127.0.0.1", 0))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.scanner = self.server.RequestHandlerClass.scanner
        self.addCleanup(self.scanner.stop, {})
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def ask(self, name, raw=None, **data):
        url = f"http://127.0.0.1:{self.server.server_port}/{name}"
        body = raw if raw is not None else json.dumps(data).encode()
        with urlopen(Request(url, body), timeout=5) as answer:  # noqa: S310
            return json.loads(answer.read())

    def begin(self, job="1-a", targets=("10.0.0.1",), kind="look"):
        return self.ask("start", job=job, kind=kind, targets=list(targets))

    def wait(self, job="1-a"):
        for _ in range(100):
            state = self.ask("state", job=job)
            if not state.get("is_running"):
                return state
            time.sleep(0.05)
        self.fail("Lượt quét không dừng")

    def test_refuses_bad_requests(self):
        for changes in (
            {"targets": ["8.8.8.8"]}, {"targets": ["10.0.0.1", "1.1.1.1"]}, {"kind": "all"},
            {"kind": ["look"]}, {"job": "../x"}, {"job": 1}, {"targets": "10.0.0.1"},
        ):  # fmt: skip
            with self.subTest(changes=changes), self.assertRaises(HTTPError) as caught:
                self.begin(**changes)
            self.assertEqual(caught.exception.code, 400)
        for name, raw in (("start", b"["), ("start", b"[]"), ("watch", b"{}"), ("x", b"{}")):
            with self.subTest(name=name, raw=raw), self.assertRaises(HTTPError):
                self.ask(name, raw)
        self.assertIsNone(self.scanner.now)

    def test_stop_kills_at_once(self):
        self.assertTrue(self.begin()["is_started"])
        while self.scanner.now.process is None:
            time.sleep(0.01)
        self.assertTrue(self.ask("state", job="1-a")["is_running"])
        self.assertEqual(self.ask("state", job="khac"), {"is_known": False})
        # Lượt cũ chưa dừng xong thì chưa nhận lượt mới.
        self.assertFalse(self.begin("2-b")["is_started"])
        state = self.wait()
        self.assertIsNone(state["hosts"])
        self.assertIsNotNone(self.scanner.now.process.returncode)
        self.assertTrue(self.begin("2-b")["is_started"])
        self.ask("stop", x=1)
        self.assertEqual(self.wait("2-b")["error"], "Đã dừng theo yêu cầu")

    def test_stops_when_nobody_asks(self):
        self.begin()
        self.scanner.now.asked_at -= 200
        threading.Thread(target=self.scanner.watch, args=[0.05], daemon=True).start()
        run = self.scanner.now
        run.join(5)
        self.assertFalse(run.is_alive())

    def test_result_and_crash(self):
        self.server.shutdown()
        self.start_server("cat")
        self.begin()
        state = self.wait()
        self.assertEqual((state["hosts"][0]["ip"], state["error"]), ("10.0.0.1", ""))
        self.server.shutdown()
        self.start_server("cat; exit 3")
        with self.assertLogs("eve.bo-quet", "ERROR"):
            self.begin()
            state = self.wait()
        self.assertIsNone(state["hosts"])
        self.assertIn("RuntimeError", state["error"])

    def test_time_limit(self):
        with mock.patch.dict(nmap.KINDS, {"look": (nmap.LOOK, 4, 0.1)}):
            run = Run("1-a", "look", ["10.0.0.1"])
            run.start()
            run.join(5)
        self.assertEqual(run.error, "Quá thời gian cho phép")
