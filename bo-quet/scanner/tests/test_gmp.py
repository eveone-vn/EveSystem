import json
import subprocess
import tempfile
import threading
import time
from hashlib import sha256
from pathlib import Path
from ssl import PEM_cert_to_DER_cert
from unittest import TestCase, mock

from scanner import gmp
from scanner.server import Scanner

from .fake_greenbone import make_server

GOOD = {"host": "10.0.0.2", "port": 9390, "mark": "a" * 64, "user": "u", "password": "p"}


class LinkTests(TestCase):
    def test_only_private_hosts(self):
        self.assertEqual(gmp.check_link(dict(GOOD)), GOOD)
        for changes in (
            {"host": "8.8.8.8"}, {"host": "127.0.0.1"}, {"host": "gvm.lan"}, {"host": 1},
            {"port": 0}, {"port": "9390"}, {"mark": "A" * 64}, {"mark": ""}, {"user": None},
            {"more": 1},
        ):  # fmt: skip
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                gmp.check_link(GOOD | changes)
        with self.assertRaises(ValueError):
            gmp.check_link(None)


class GreenboneTests(TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.cert, cls.key = (str(Path(folder.name, name)) for name in ("c.pem", "k.pem"))
        subprocess.run(  # noqa: S603
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",  # noqa: S607
             "-nodes", "-subj", "/CN=thu", "-days", "2", "-keyout", cls.key, "-out", cls.cert],
            check=True, capture_output=True,
        )  # fmt: skip

    def setUp(self):
        self.server = make_server(("127.0.0.1", 0), self.cert, self.key, "mat khau & <la>")
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.store = self.server.store
        mark = sha256(PEM_cert_to_DER_cert(Path(self.cert).read_text())).hexdigest()
        self.link = GOOD | {
            "host": "127.0.0.1",
            "port": self.server.server_address[1],
            "mark": mark,
            "password": "mat khau & <la>",
        }
        self.told = []
        gmp.Gmp.known = (None, {})

    def look(self, ending=None, **more):
        ending = ending or threading.Event()
        return gmp.look(self.link, ["10.0.0.5"], ending, self.told.append, every=0.01, **more)

    def test_whole_scan(self):
        results, is_whole = self.look()
        self.assertTrue(is_whole)
        self.assertEqual(self.told, [0, 40, 100])
        (row,) = results
        self.assertEqual(
            (row["ip"], row["port"], row["severity"], row["cves"], row["summary"]),
            ("10.0.0.5", "443/tcp", 7.7, ["CVE-2021-23017"], "Bản nginx này có lỗi."),
        )
        json.dumps(results)
        ((hosts, config),) = self.store.scanned
        self.assertEqual(hosts, ["10.0.0.5"])
        # Không có phép thử tấn công, phá dữ liệu, làm treo dịch vụ nào.
        safe = {"General": {f"8.{n}": n for n in (0, 1, 2, 3, 10)}, "SSL and TLS": {"10.3": 3}}
        self.assertEqual(config["families"], safe)
        self.assertEqual(config["values"], gmp.SETTINGS)
        self.assertEqual(self.store.things, {})

    def test_never_starts_with_banned_checks(self):
        self.store.keeps_banned = True
        with self.assertRaisesRegex(gmp.GmpError, "bộ kiểm tra an toàn"):
            self.look()
        self.assertEqual(self.store.scanned, [])
        self.assertEqual(self.store.things, {})

    def test_password_only_goes_to_the_right_machine(self):
        self.link["mark"] = "0" * 64
        with self.assertRaisesRegex(gmp.GmpError, "Vân tay"):
            self.look()
        self.assertEqual(self.store.asked, [])

    def test_wrong_password_and_nobody_home(self):
        self.link["password"] = "sai"
        with self.assertRaisesRegex(gmp.GmpError, "tài khoản"):
            gmp.check(self.link)
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaisesRegex(gmp.GmpError, "Không nối được"):
            gmp.check(self.link)

    def test_check(self):
        self.assertEqual(gmp.check(self.link), {"version": "22.7", "feed": "202610050609"})
        self.store.is_loading = True
        self.assertEqual(gmp.check(self.link)["feed"], "")
        with self.assertRaisesRegex(gmp.GmpError, "nạp dữ liệu quá lâu"):
            self.look(patience=0)

    def test_stop_ends_the_task_there(self):
        self.store.steps = [("Running", 10)]
        ending = threading.Event()
        threading.Timer(0.3, ending.set).start()
        with mock.patch.object(gmp.time, "sleep"):
            self.assertEqual(self.look(ending), ([], False))
        self.assertIn("stop_task", self.store.asked)
        self.assertEqual(self.store.things, {})

    def test_failure_there(self):
        self.store.steps = [("Interrupted", 5)]
        with self.assertRaisesRegex(gmp.GmpError, "Interrupted"):
            self.look()
        self.assertEqual(self.store.things, {})

    def test_scanner_runs_and_cleans_after_restart(self):
        scanner = Scanner()
        allow = mock.patch.object(gmp, "check_link", lambda link: link)
        allow.start()
        self.addCleanup(allow.stop)
        real = gmp.look
        fast = mock.patch.object(gmp, "look", lambda *args: real(*args, every=0.01))
        fast.start()
        self.addCleanup(fast.stop)
        ask = {"job": "1-a", "kind": "deep", "targets": ["10.0.0.5"], "greenbone": self.link}
        self.assertTrue(scanner.start(ask)["is_started"])
        scanner.now.join(10)
        (host,) = scanner.state({"job": "1-a"})["hosts"]
        self.assertEqual((host["ip"], len(host["results"])), ("10.0.0.5", 1))
        self.assertEqual(scanner.stop({"job": "1-a"}), {"is_running": False, "problem": ""})

        # Bộ quét khởi động lại giữa lượt: việc trên Greenbone vẫn chạy, lệnh dừng phải dọn được.
        self.store.steps = [("Running", 10)]
        with gmp.Gmp(self.link) as line:
            line.begin(["10.0.0.5"])
        with mock.patch.object(gmp.time, "sleep"):
            reborn = Scanner()
            while reborn.stop({"job": "2-b", "greenbone": self.link})["is_running"]:
                time.sleep(0.01)
        self.assertEqual(self.store.things, {})
        self.link["port"] = 1
        answer = Scanner().stop({"job": "2-b", "greenbone": self.link})
        self.assertIn("Không nối được", answer["problem"])
