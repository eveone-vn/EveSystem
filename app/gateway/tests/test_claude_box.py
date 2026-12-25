"""Hộp Claude Code với một chương trình claude giả, xem claude-gia.py."""

import io
import json
import os
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from gateway import claude_box
from gateway.net import call, read_json

from .base import IMAGE, TOOL, TURNS

TOKEN = "sk-ant-oat01-" + "t" * 40
FAKE = Path(__file__).with_name("claude-gia.py")


class BoxTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.seen = Path(folder.name) / "da-thay.json"
        program = Path(folder.name) / "claude"
        program.write_text(f'#!/bin/sh\nexec {sys.executable} {FAKE} "$@"\n')
        program.chmod(0o755)
        for patch in (
            mock.patch.object(claude_box, "CLAUDE", str(program)),
            # LANG là biến duy nhất được giữ mà không ảnh hưởng gì, dùng để nhận lại điều đã thấy.
            mock.patch.dict(os.environ, LANG=str(self.seen), DB_PASSWORD="khong-duoc-lo"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        server = claude_box.make_server(("127.0.0.1", 0))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def post(self, name, **body):
        return read_json(call(f"{self.url}/{name}", body=body or {"x": 1}))

    def ask(self, text="Vì sao?", **more):
        question = {"model": "claude-opus-5-6", "rules": "Trả lời ngắn", "tools": [], **more}
        question.setdefault("turns", [{"role": "user", "text": text}])
        with call(f"{self.url}/ask", body={"token": TOKEN, "question": question}) as answer:
            return [json.loads(line) for line in answer]

    def test_sign_in(self):
        began = self.post("start")
        self.assertEqual(
            began["link"], "https://claude.com/cai/oauth/authorize?code=true&state=abc"
        )
        self.assertIn("error", self.post("finish", id="khac", code="ma-dung-123"))
        self.assertEqual(
            self.post("finish", id=began["id"], code=" ma-dung-123\n"), {"token": TOKEN}
        )
        self.assertIn("error", self.post("finish", id=began["id"], code="ma-dung-123"))

    def test_wrong_code(self):
        began = self.post("start")
        self.assertIn("chép lại", self.post("finish", id=began["id"], code="ngắn")["error"]["text"])
        problem = self.post("finish", id=began["id"], code="ma-sai-1234")["error"]
        self.assertIn("không nhận mã này", problem["text"])

    def test_new_sign_in_ends_the_old_one(self):
        first = self.post("start")
        self.post("start")
        self.assertIn("error", self.post("finish", id=first["id"], code="ma-dung-123"))
        self.assertEqual(self.post("cancel"), {})

    def test_answer(self):
        self.assertEqual(
            self.ask(effort="high"),
            [{"text": "Để em xem"}, {"done": {"in": 11, "out": 9, "used": None}}],
        )
        seen = json.loads(self.seen.read_text())
        self.assertEqual(seen["env"]["CLAUDE_CODE_OAUTH_TOKEN"], TOKEN)
        self.assertNotIn("DB_PASSWORD", seen["env"])
        self.assertEqual(seen["env"]["ENABLE_TOOL_SEARCH"], "false")
        self.assertNotIn(TOKEN, " ".join(seen["argv"]))
        self.assertFalse(Path(seen["env"]["HOME"]).exists())
        given = dict(zip(seen["argv"], seen["argv"][1:], strict=False))
        self.assertEqual((given["--tools"], given["--max-turns"]), ("", "1"))
        self.assertEqual((given["--effort"], given["--model"]), ("high", "claude-opus-5-6"))

    def test_only_tools_of_evesystem_are_passed_on(self):
        rows = self.ask("TÌM giúp anh", tools=[TOOL])
        call_row = {"call": {"id": "t1", "name": "tim", "arguments": '{"cau": "VPN"}'}}
        self.assertEqual(rows[1:-1], [call_row])

    def test_problems(self):
        limit = self.ask("HẾT LƯỢT")[-1]["error"]
        self.assertEqual((limit["kind"], limit["until"]), ("limit", 1900000000))
        self.assertEqual(self.ask("SAI MÃ")[-1]["error"]["kind"], "auth")
        self.assertEqual(self.ask("IM LẶNG")[-1]["error"]["kind"], "down")

    def test_three_at_once(self):
        for _ in range(3):
            claude_box.MOST_AT_ONCE.acquire()
        try:
            self.assertIn("3 câu", self.ask()[-1]["error"]["text"])
        finally:
            for _ in range(3):
                claude_box.MOST_AT_ONCE.release()

    def test_unknown_paths(self):
        for name in ("SignIn", "__init__", "stop"):
            self.assertEqual(call(f"{self.url}/{name}", body={"x": 1}).status, 404)
        self.assertEqual(call(f"{self.url}/ask", body={"x": 1}).status, 400)


class WordsTests(TestCase):
    def test_turns_become_one_message(self):
        content = claude_box.message_of(TURNS)["message"]["content"]
        self.assertEqual(content[0]["source"]["data"], IMAGE.partition(",")[2])
        text = content[1]["text"]
        mark = text.split("ngăn bằng dấu ")[1][:12]
        self.assertIn(f"[{mark}: trợ lý gọi công cụ tim, mã b1]", text)
        self.assertNotEqual(mark, claude_box._wrap(TURNS).split("ngăn bằng dấu ")[1][:12])

    def test_token_is_read_only_from_a_whole_line(self):
        self.assertEqual(claude_box.token_in(f"abc\n{TOKEN[:-5]}"), "")
        self.assertEqual(claude_box.token_in(f"abc\n\x1b[1m{TOKEN}\x1b[0m\r\n"), TOKEN)

    def test_link_must_be_of_claude(self):
        for link in ("https://claude.ai.vi-du.example/oauth/authorize?a", "https://claude.ai/abc"):
            self.assertEqual(claude_box.link_in(link), "")

    def test_tool_list_cannot_run_anything(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "cong-cu.json"
            path.write_text(json.dumps([TOOL]))
            asked = [
                {"id": 1, "method": "initialize", "params": {"protocolVersion": "x"}},
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"},
                {"id": 3, "method": "tools/call", "params": {"name": "tim"}},
            ]
            rows, out = "\n".join(map(json.dumps, asked)), io.StringIO()
            with mock.patch("sys.stdin", io.StringIO(rows)), mock.patch("sys.stdout", out):
                claude_box.show_tools(path)
        said = [json.loads(row) for row in out.getvalue().splitlines()]
        self.assertEqual([row["id"] for row in said], [1, 2, 3])
        self.assertEqual(said[1]["result"]["tools"][0]["name"], "tim")
        self.assertIn("error", said[2])
