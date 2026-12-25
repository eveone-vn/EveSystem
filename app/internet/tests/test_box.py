import json
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, override_settings

from internet import box, client

RESULT = {
    "server": {"name": "Singapore", "url": "https://sg.example"},
    "client": {"ip": "203.0.113.9"},
    "ping": 31.25,
    "jitter": 1.5,
    "upload": 201.129,
    "download": 482.004,
    "share": "",
}


def server(key=1, address="https://sg.example/", **more):
    paths = {"dlURL": "g.php", "ulURL": "e.php", "pingURL": "e.php", "getIpURL": "ip.php"}
    return {"id": key, "name": f"Nơi {key}", "server": address} | paths | more


class List(BaseHTTPRequestHandler):
    body = b"[]"

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *arguments):
        pass


class BoxTests(SimpleTestCase):
    def setUp(self):
        self.serve(List, "LIST_URL")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.patch(box, "desk", box.Desk())

    def patch(self, *arguments):
        patch = mock.patch.object(*arguments)
        patch.start()
        self.addCleanup(patch.stop)

    def serve(self, handler, name=""):
        found = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=found.serve_forever, daemon=True).start()
        self.addCleanup(found.server_close)
        self.addCleanup(found.shutdown)
        address = f"http://127.0.0.1:{found.server_port}"
        if name:
            self.patch(box, name, address)
        return address

    def listed(self, *rows):
        self.patch(List, "body", json.dumps(rows).encode())

    def program(self, result, code=0):
        """librespeed-cli giả: ghi lại đầu vào, in kết quả định trước."""
        file = self.folder / "cli"
        text = json.dumps(result)
        file.write_text(
            f'#!/bin/sh\necho "$@" > {self.folder}/args\ncat > {self.folder}/in\n'
            f"cat <<'EOF'\n{text}\nEOF\nexit {code}\n"
        )
        os.chmod(file, 0o700)
        self.patch(box, "PROGRAM", str(file))

    def test_measures_without_sending_the_result_anywhere(self):
        self.listed(server(1), server(2))
        self.program([RESULT])
        found = box.measure(2)
        self.assertEqual(
            found,
            {"down": 482.0, "up": 201.13, "ping": 31.25, "jitter": 1.5, "server": "Singapore"},
        )
        words = (self.folder / "args").read_text().split()
        self.assertEqual(words[words.index("--duration") + 1], "15")
        self.assertFalse({"--share", "--telemetry-level"} & set(words))
        given = json.loads((self.folder / "in").read_text())
        self.assertEqual([row["id"] for row in given], [2])

    def test_only_https_on_the_usual_port(self):
        self.patch(box, "LIST_URL", "https://librespeed.example")
        fine = [server(), server(address="//sg.example/a")]
        bad = [
            server(address="https://sg.example:8443/"),
            server(address="https://a@sg.example/"),
            server(address="https://sg.example:x/"),
            server(key="1"),
            server(dlURL=None),
            {"id": 1},
            "chữ",
        ]
        self.assertTrue(all(box._is_fine(row) for row in fine))
        self.assertFalse(any(box._is_fine(row) for row in bad))

    def test_says_what_went_wrong(self):
        with self.assertRaisesMessage(box.Problem, "Danh sách máy chủ đo rỗng"):
            box.measure()
        self.listed(server(1))
        with self.assertRaisesMessage(box.Problem, "không còn trong danh sách"):
            box.measure(9)
        for result, code, text in (
            ([RESULT], 1, "có thể đang mất Internet"),
            ([], 0, "Không đọc được kết quả đo"),
            ([RESULT | {"download": "nhanh"}], 0, "Không đọc được kết quả đo"),
            ([RESULT | {"download": 0, "upload": 0}], 0, "không trả lời"),
        ):
            self.program(result, code)
            with self.subTest(text=text), self.assertRaisesMessage(box.Problem, text):
                box.measure()

    def test_client_talks_to_the_box(self):
        self.listed(server(1), server(2))
        self.program([RESULT])
        with override_settings(SPEED_URL=self.serve(box.Handler)):
            self.assertTrue(client.measure("do-1", None))
            for _ in range(100):
                if not (state := client.state())["busy"]:
                    break
                time.sleep(0.05)
            self.assertEqual((state["job"], state["value"]["down"]), ("do-1", 482.0))
            box.desk.is_busy = True
            self.assertFalse(client.measure("do-2", 1))
            box.desk.is_busy = False
            self.assertEqual(client._call("POST", "/do", job="x", server="1; ls")[0], 400)
            self.assertEqual(client._call("POST", "/khac", job="x")[0], 404)
        with override_settings(SPEED_URL="http://127.0.0.1:9"), self.assertRaises(client.BoxDown):
            client.state()
