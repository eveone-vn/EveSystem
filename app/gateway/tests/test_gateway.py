import json
import threading
import time
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from gateway import chatgpt, hearing, net, ollama
from gateway.net import AiError
from gateway.server import Gateway, make_server
from gateway.vault import Vault

from .fake import FakeOpenAI, claude_said, deepseek_said, jwt, ollama_said, said

KEY, OTHER = b"k" * 32, b"o" * 32
ABOUT = {chatgpt.AUTH_CLAIM: {"chatgpt_account_id": "acc-1", "chatgpt_plan_type": "plus"}}
QUESTION = {
    "way": "chatgpt",
    "model": "gpt-thu",
    "rules": "Trả lời ngắn",
    "turns": [{"role": "user", "text": "Vì sao?"}],
}


def tokens(name, life=3600):
    return {
        "access_token": jwt(exp=time.time() + life, n=name),
        "refresh_token": f"refresh-{name}",
        "id_token": jwt(**ABOUT),
    }


class Base(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.openai = FakeOpenAI()
        for target, value in (
            ("gateway.net._open", self.openai.open),
            ("gateway.chatgpt.SHORTEST_WAIT", 0.01),
        ):
            patch = mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.gateway = Gateway(self.folder)

    def save(self, name="cu", life=3600):
        self.gateway.vault.change(KEY, chatgpt=chatgpt.tokens_from(tokens(name, life)))

    def state(self):
        return self.gateway.state(KEY, {})["chatgpt"]

    def ask(self, **changes):
        return list(self.gateway.ask(KEY, QUESTION | changes))

    def fails(self, kind, **changes):
        with self.assertRaises(AiError) as caught:
            self.ask(**changes)
        self.assertEqual(caught.exception.kind, kind)
        return caught.exception


class VaultTests(Base):
    def test_only_the_right_key_opens_it(self):
        vault = Vault(self.folder)
        vault.change(KEY, openai="sk-bi-mat")
        self.assertEqual(vault.load(KEY), {"openai": "sk-bi-mat"})
        self.assertEqual(vault.load(OTHER), {})
        self.assertNotIn(b"bi-mat", vault.path.read_bytes())
        self.assertEqual(vault.path.stat().st_mode & 0o777, 0o600)

    def test_damaged_file_means_not_connected(self):
        vault = Vault(self.folder)
        for raw in (b"", b"x", b"x" * 100):
            vault.path.write_bytes(raw)
            self.assertEqual(vault.load(KEY), {})

    def test_removing_the_last_value_removes_the_file(self):
        vault = Vault(self.folder)
        vault.change(KEY, openai="a", chatgpt={"b": 1})
        vault.change(KEY, openai=None)
        self.assertEqual(vault.load(KEY), {"chatgpt": {"b": 1}})
        vault.change(KEY, chatgpt=None)
        self.assertFalse(vault.path.exists())


class SignInTests(Base):
    CODE = {"device_auth_id": "may-1", "user_code": "WXYZ-12345", "interval": 0.01}

    def wait_until(self, wanted):
        for _ in range(300):
            if self.state()["state"] == wanted:
                return
            time.sleep(0.01)
        self.fail(self.state())

    def test_sign_in(self):
        self.openai.will("/usercode", 200, self.CODE)
        self.openai.will("/deviceauth/token", 403, {})
        self.openai.will(
            "/deviceauth/token", 200, {"authorization_code": "ma", "code_verifier": "kiem"}
        )
        self.openai.will("/oauth/token", 200, tokens("moi"))
        state = self.gateway.connect(KEY, {})["chatgpt"]
        self.assertEqual((state["state"], state["code"]), ("waiting", "WXYZ-12345"))
        self.assertEqual(state["link"], "https://auth.openai.com/codex/device")
        self.wait_until("on")
        self.assertEqual(self.state()["plan"], "plus")
        self.assertNotIn("refresh-moi", json.dumps(self.gateway.state(KEY, {})))
        self.assertEqual(self.gateway.vault.load(KEY)["chatgpt"]["account"], "acc-1")

    def test_cancel_drops_the_code(self):
        self.openai.will("/usercode", 200, self.CODE)
        self.openai.will("/deviceauth/token", 403, {})
        self.gateway.connect(KEY, {})
        self.assertEqual(self.gateway.cancel(KEY, {})["chatgpt"]["state"], "off")
        time.sleep(0.05)
        count = len(self.openai.calls)
        time.sleep(0.05)
        self.assertEqual(len(self.openai.calls), count)

    def test_cancel_while_openai_is_answering(self):
        run = chatgpt.SignIn("may", "MA", 0.01, KEY)
        self.openai.will(
            "/deviceauth/token", 200, {"authorization_code": "ma", "code_verifier": "kiem"}
        )
        self.openai.will("/oauth/token", 200, tokens("moi"))
        self.gateway.chatgpt.sign_in = None
        self.assertTrue(self.gateway.chatgpt._poll(run))
        self.assertEqual(self.state()["state"], "off")

    def test_code_runs_out(self):
        self.openai.will("/usercode", 200, self.CODE)
        with mock.patch("gateway.chatgpt.SESSION", -1):
            self.gateway.connect(KEY, {})
            self.wait_until("off")
        self.assertIn("quá 15 phút", self.state()["reason"])

    def test_odd_answers_are_refused(self):
        for status, body in (
            (400, {}),
            (200, {}),
            (200, b"<html>"),
            (200, self.CODE | {"user_code": "<script>"}),
            (200, self.CODE | {"device_auth_id": 5}),
        ):
            with self.subTest(body=body):
                self.openai.answers.clear()
                self.openai.will("/usercode", status, body)
                with self.assertRaises(AiError):
                    self.gateway.connect(KEY, {})
                self.assertEqual(self.state()["state"], "off")


class AskTests(Base):
    def test_answer(self):
        self.save()
        headers = {"x-codex-primary-used-percent": "41.6", "x-codex-secondary-used-percent": "12"}
        self.openai.will("/codex/responses", 200, said("Vì ", "\ue200nguồn\ue201mất điện"), headers)
        *texts, done = self.ask()
        self.assertEqual("".join(piece["text"] for piece in texts), "Vì mất điện")
        self.assertEqual(done, {"done": {"in": 100, "out": 20, "used": 42}})
        self.assertEqual(self.state()["used"], 42)
        _, headers, sent = self.openai.calls[-1]
        self.assertEqual(headers["Chatgpt-account-id"], "acc-1")
        self.assertIs(sent["store"], False)
        self.assertEqual(sent["instructions"], "Trả lời ngắn")

    def test_tools_and_images(self):
        self.save()
        self.openai.will("/codex/responses", 200, said(calls=[("tim", {"cau": "VPN"})]))
        tool = {"name": "tim", "description": "Tìm", "parameters": {"type": "object"}}
        image = "data:image/jpeg;base64,AAAA"
        turns = [
            {"role": "user", "text": "Xem ảnh", "image": image, "la": 1},
            {"role": "call", "id": "goi-0", "name": "tim", "arguments": "{}"},
            {"role": "result", "id": "goi-0", "text": "Không thấy"},
        ]
        call, _ = self.ask(turns=turns, tools=[tool | {"la": 1}])
        self.assertEqual(
            call, {"call": {"id": "goi-1", "name": "tim", "arguments": '{"cau": "VPN"}'}}
        )
        sent = self.openai.calls[-1][2]
        self.assertEqual(sent["tools"], [{"type": "function", "strict": False} | tool])
        self.assertIs(sent["parallel_tool_calls"], False)
        self.assertEqual(
            sent["input"],
            [
                {
                    "type": "message",
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": "Xem ảnh"},
                        {"type": "input_image", "image_url": image},
                    ],
                },
                {
                    "type": "function_call",
                    "call_id": "goi-0",
                    "name": "tim",
                    "arguments": "{}",
                },
                {"type": "function_call_output", "call_id": "goi-0", "output": "Không thấy"},
            ],
        )

    def test_odd_calls_are_refused(self):
        self.save()
        many = [("tim", "{}")] * (hearing.MOST_CALLS + 1)
        long = [("tim", "a" * hearing.LONGEST_ANSWER), ("tim", "a")]
        for body in (said(calls=many), said(calls=long)):
            self.openai.answers.clear()
            self.openai.will("/codex/responses", 200, body)
            self.fails("refused")
        item = {"type": "function_call", "call_id": 5, "name": "tim", "arguments": "{}"}
        row = {"type": "response.output_item.done", "item": item}
        self.openai.answers.clear()
        self.openai.will("/codex/responses", 200, b"data: " + json.dumps(row).encode() + b"\n\n")
        self.fails("refused")

    def test_old_token_is_renewed_once_for_everyone(self):
        self.save("cu", life=10)
        self.openai.will("/oauth/token", 200, tokens("moi"))
        self.openai.will("/codex/responses", 200, said("ừ"))
        threads = [threading.Thread(target=self.ask) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        renewed = [sent for url, _, sent in self.openai.calls if url.endswith("/oauth/token")]
        self.assertEqual(len(renewed), 1)
        self.assertEqual(renewed[0]["refresh_token"], ["refresh-cu"])
        self.assertEqual(self.gateway.vault.load(KEY)["chatgpt"]["refresh"], "refresh-moi")

    def test_refused_token_is_renewed_then_tried_again(self):
        self.save()
        self.openai.will("/codex/responses", 401, {})
        self.openai.will("/codex/responses", 200, said("ừ"))
        self.openai.will("/oauth/token", 200, tokens("moi"))
        self.assertEqual(self.ask()[0], {"text": "ừ"})

    def test_expired_sign_in_asks_to_connect_again(self):
        self.save(life=10)
        self.openai.will("/oauth/token", 400, {"error": "invalid_grant"})
        self.fails("auth")
        self.assertEqual(self.state()["state"], "refused")
        count = len(self.openai.calls)
        self.fails("auth")
        self.assertEqual(len(self.openai.calls), count)

    def test_outage_keeps_the_sign_in(self):
        self.save(life=10)
        self.openai.will("/oauth/token", 503, {})
        self.fails("down")
        self.assertEqual(self.state()["state"], "on")

    def test_limit(self):
        self.save()
        until = int(time.time()) + 3600
        body = {"error": {"type": "usage_limit_reached", "resets_at": until}}
        self.openai.will("/codex/responses", 429, body)
        self.assertEqual(self.fails("limit").until, until)
        self.assertEqual(self.state()["limited_until"], until)
        # Không tự chuyển sang API key trả phí.
        self.gateway.vault.change(KEY, openai="sk-" + "a" * 30)
        self.fails("limit")
        self.assertFalse(any("api.openai.com/v1" in url for url, _, _ in self.openai.calls))

    def test_problems_are_explained(self):
        self.save()
        failed = {"type": "response.failed", "response": {"error": {"code": "rate_limit_exceeded"}}}
        for status, body, kind in (
            (403, {}, "refused"),
            (500, {}, "down"),
            (404, {}, "model"),
            (400, {"detail": "The model is not supported when using Codex"}, "model"),
            (400, {"error": {"message": "câu hỏi bí mật"}}, "refused"),
            (200, b"", "down"),
            (200, said(), "refused"),
            (200, b"data: " + json.dumps(failed).encode() + b"\n", "limit"),
            (200, ConnectionResetError(), "down"),
        ):
            with self.subTest(status=status, body=body):
                self.openai.answers.clear()
                self.openai.will("/codex/responses", status, body)
                self.assertNotIn("bí mật", self.fails(kind).text)

    def test_disconnect_and_stop_end_the_running_answer(self):
        for action in ("stop", "disconnect"):
            with self.subTest(action):
                self.save()
                self.openai.will("/codex/responses", 200, said("một", "hai"))
                answer = self.gateway.ask(KEY, QUESTION)
                next(answer)
                getattr(self.gateway, action)(KEY, {})
                with self.assertRaises(AiError) as caught:
                    next(answer)
                self.assertEqual(caught.exception.kind, "stopped")
        self.fails("auth")

    def test_too_long_answer_is_cut(self):
        self.save()
        self.openai.will("/codex/responses", 200, said("a" * (hearing.LONGEST_ANSWER + 1)))
        self.fails("refused")

    def test_models(self):
        self.save()
        rows = [
            {"slug": "sau", "priority": 9},
            {"slug": "dau", "priority": 1},
            {"slug": "an", "priority": 0, "visibility": "hide"},
            {"slug": "<b>", "priority": 0},
            "la",
        ]
        self.openai.will(f"client_version={chatgpt.CLIENT_VERSION}", 200, {"models": rows})
        self.assertEqual(self.gateway.models(KEY, {}), {"models": ["dau", "sau"]})

    def test_api_key(self):
        key = "sk-proj-" + "a" * 30
        for bad in ("abc", "sk-ngan", key + "\n", 5, None):
            with self.subTest(bad), self.assertRaises(AiError):
                self.gateway.save_key(KEY, {"way": "openai", "value": bad})
        self.fails("auth", way="openai")
        state = self.gateway.save_key(KEY, {"way": "openai", "value": key})
        self.assertEqual(state["keys"], ["openai"])
        self.openai.will("api.openai.com/v1/responses", 200, said("ừ"))
        self.assertEqual(self.ask(way="openai")[0], {"text": "ừ"})
        _, headers, sent = self.openai.calls[-1]
        self.assertEqual(headers["Authorization"], f"Bearer {key}")
        self.assertEqual(sent["max_output_tokens"], net.MOST_TOKENS)
        state = self.gateway.save_key(KEY, {"way": "openai", "value": ""})
        self.assertEqual(state["keys"], [])


TOOL = {"name": "tim", "description": "Tìm", "parameters": {"type": "object"}}
IMAGE = "data:image/jpeg;base64,AAAA"
TURNS = [
    {"role": "user", "text": "Xem ảnh", "image": IMAGE},
    {"role": "assistant", "text": "Để em tìm"},
    {"role": "call", "id": "b1", "name": "tim", "arguments": '{"cau": "VPN"}'},
    {"role": "result", "id": "b1", "text": "Không thấy"},
]
ADDRESS = "http://10.0.0.5:11434"


class OtherMakerTests(Base):
    """Claude, DeepSeek, Ollama: cùng một câu hỏi, cùng một kiểu trả lời về EveSystem."""

    PATHS = {
        "claude": ("api.anthropic.com/v1/messages", claude_said),
        "deepseek": ("api.deepseek.com/chat/completions", deepseek_said),
        "ollama": (f"{ADDRESS}/api/chat", ollama_said),
    }
    KEYS = {"claude": "sk-ant-" + "a" * 30, "deepseek": "sk-" + "b" * 32}

    def setUp(self):
        super().setUp()
        for way, value in self.KEYS.items():
            self.gateway.save_key(KEY, {"way": way, "value": value})

    def will(self, way, status, body, **more):
        self.openai.answers.clear()
        self.openai.will(self.PATHS[way][0], status, body, **more)

    def try_it(self, way, **changes):
        return self.ask(**{"way": way, "address": ADDRESS} | changes)

    def problem(self, way, **changes):
        with self.assertRaises(AiError) as caught:
            self.try_it(way, **changes)
        return caught.exception

    def test_all_speak_alike(self):
        for way, (_, answers) in self.PATHS.items():
            with self.subTest(way):
                self.will(way, 200, answers("Để ", "xem", calls=[("tim", {"cau": "Đà"})]))
                one, two, call, done = self.try_it(way, turns=TURNS, tools=[TOOL])
                self.assertEqual(one["text"] + two["text"], "Để xem")
                self.assertEqual(call["call"]["name"], "tim")
                self.assertTrue(call["call"]["id"])
                self.assertEqual(json.loads(call["call"]["arguments"]), {"cau": "Đà"})
                self.assertEqual(done, {"done": {"in": 100, "out": 20, "used": None}})

    def test_what_claude_gets(self):
        self.will("claude", 200, claude_said("ừ"))
        self.try_it("claude", turns=TURNS, tools=[TOOL])
        _, headers, sent = self.openai.calls[-1]
        self.assertEqual(headers["X-api-key"], self.KEYS["claude"])
        self.assertNotIn("Authorization", headers)
        self.assertEqual((sent["system"], sent["max_tokens"]), ("Trả lời ngắn", net.MOST_TOKENS))
        self.assertEqual(sent["tools"][0]["input_schema"], TOOL["parameters"])
        user, said, wanted, result = sent["messages"]
        self.assertEqual(
            user["content"][0]["source"],
            {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"},
        )
        self.assertEqual((said["role"], wanted["role"]), ("assistant", "assistant"))
        self.assertEqual(wanted["content"][0]["input"], {"cau": "VPN"})
        self.assertEqual((result["role"], result["content"][0]["tool_use_id"]), ("user", "b1"))

    def test_what_deepseek_gets(self):
        self.will("deepseek", 200, deepseek_said("ừ"))
        self.try_it("deepseek", turns=TURNS, tools=[TOOL])
        _, headers, sent = self.openai.calls[-1]
        self.assertEqual(headers["Authorization"], f"Bearer {self.KEYS['deepseek']}")
        self.assertEqual(sent["thinking"], {"type": "disabled"})
        roles = [message["role"] for message in sent["messages"]]
        self.assertEqual(roles, ["system", "user", "assistant", "tool"])
        self.assertEqual(sent["messages"][2]["tool_calls"][0]["id"], "b1")
        self.assertEqual(sent["messages"][1]["content"][1]["image_url"]["url"], IMAGE)

    def test_what_ollama_gets(self):
        self.will("ollama", 200, ollama_said("ừ"))
        self.try_it("ollama", turns=TURNS, tools=[TOOL])
        _, headers, sent = self.openai.calls[-1]
        self.assertNotIn("Authorization", headers)
        self.assertEqual(sent["messages"][1]["images"], ["AAAA"])
        function = sent["messages"][3]["tool_calls"][0]["function"]
        self.assertEqual(function, {"name": "tim", "arguments": {"cau": "VPN"}})
        self.assertEqual(sent["messages"][4]["tool_name"], "tim")

    def test_problems_are_explained(self):
        low = {"error": {"type": "invalid_request_error", "message": "Your credit balance is low"}}
        for way, status, body, kind, words in (
            ("claude", 401, {}, "auth", "Claude không nhận API key"),
            ("claude", 400, low, "limit", "Claude đã hết tiền"),
            ("claude", 529, {}, "down", "529"),
            ("claude", 404, {}, "model", ""),
            ("claude", 200, claude_said("a", stop="refusal"), "refused", "từ chối"),
            ("claude", 200, claude_said("a").rsplit(b"data:", 1)[0], "down", "giữa chừng"),
            ("claude", 200, claude_said(stop="max_tokens", calls=[("tim", {})]), "refused", "cắt"),
            ("deepseek", 401, {}, "auth", "DeepSeek không nhận API key"),
            ("deepseek", 402, {}, "limit", "DeepSeek đã hết tiền"),
            ("deepseek", 200, deepseek_said("a").split(b"data:")[1], "down", ""),
            ("deepseek", 200, deepseek_said(stop="length", calls=[("t", {})]), "refused", "cắt"),
            ("ollama", 404, {}, "model", "chưa có model"),
            ("ollama", 500, {}, "down", "bộ nhớ"),
            ("ollama", 200, b'{"error": "het bo nho"}', "down", "Ollama báo lỗi"),
            ("ollama", 200, ConnectionRefusedError(), "down", "Không tới được Ollama"),
            ("ollama", 200, ollama_said(), "refused", "không trả lời"),
        ):
            with self.subTest(way=way, status=status, words=words):
                self.will(way, status, body)
                problem = self.problem(way)
                self.assertEqual(problem.kind, kind, problem.text)
                self.assertIn(words, problem.text)

    def test_missing_or_odd_key(self):
        for way in self.KEYS:
            self.gateway.save_key(KEY, {"way": way, "value": ""})
            self.assertEqual(self.problem(way).kind, "auth")
        for way, value in (
            ("claude", self.KEYS["deepseek"]),
            ("deepseek", self.KEYS["claude"]),
            ("openai", self.KEYS["claude"]),
        ):
            with self.subTest(way), self.assertRaises(AiError):
                self.gateway.save_key(KEY, {"way": way, "value": value})
        self.assertEqual(self.openai.calls, [])

    def test_ollama_only_inside_the_network(self):
        for bad in (
            None,
            5,
            "",
            "http://8.8.8.8:11434",
            "http://127.0.0.1:11434",
            "http://169.254.169.254:80",
            "http://10.0.0.5:11434/x",
            "http://10.0.0.5:11434?x=",
            "http://a:b@10.0.0.5:11434",
            "http://10.0.0.5",
            "http://10.0.0.5:99999",
            "http://10.0.0.999:80",
            "http://may-chu:11434",
            "file:///etc/passwd",
            "http://10.0.0.5:11434\n",
        ):
            with self.subTest(bad):
                self.assertEqual(self.problem("ollama", address=bad).kind, "refused")
                with self.assertRaises(AiError):
                    self.gateway.models(KEY, {"way": "ollama", "address": bad})
        self.assertEqual(self.openai.calls, [])

    def test_ollama_models_and_size(self):
        rows = [{"name": "qwen3:8b"}, {"name": "llama3.2:3b"}, {"name": "a b"}, 5]
        self.openai.will("/api/tags", 200, {"models": rows})
        listed = self.gateway.models(KEY, {"way": "ollama", "address": ADDRESS})
        self.assertEqual(listed, {"models": ["llama3.2:3b", "qwen3:8b"]})
        long = [{"role": "user", "text": "a" * (ollama.MOST_LETTERS + 1)}]
        self.assertIn("quá sức", self.problem("ollama", turns=long).text)


class NetTests(TestCase):
    def test_redirects_are_not_followed(self):
        self.assertIsNone(net.NoRedirect().redirect_request(None, None, 302, "", {}, "http://x"))


class ServerTests(Base):
    def setUp(self):
        super().setUp()
        self.server = make_server(self.folder, ("127.0.0.1", 0))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self, path, data, key=None):
        key = KEY.hex() if key is None else key
        url = f"http://127.0.0.1:{self.server.server_port}{path}"
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        request = Request(url, data=raw, headers={"X-Eve-Key": key})  # noqa: S310
        try:
            with urlopen(request, timeout=5) as answer:  # noqa: S310
                return answer.status, [json.loads(line) for line in answer]
        except HTTPError as error:
            with error:
                return error.code, []

    def test_stream(self):
        self.save()
        self.openai.will("/codex/responses", 200, said("một", "hai"))
        status, rows = self.post("/ask", QUESTION)
        self.assertEqual((status, rows[0], rows[1]), (200, {"text": "một"}, {"text": "hai"}))
        self.openai.answers.clear()
        self.openai.will("/codex/responses", 500, {})
        self.assertEqual(self.post("/ask", QUESTION)[1][0]["error"]["kind"], "down")

    def test_only_known_actions(self):
        self.assertEqual(self.post("/state", {})[1][0]["chatgpt"]["state"], "off")
        for path in ("/", "/vault", "/__init__", "/_question", "/chatgpt", "/ask/x"):
            with self.subTest(path):
                self.assertEqual(self.post(path, {})[0], 404)

    def test_bad_requests(self):
        turn = QUESTION["turns"][0]
        for data in (
            b"x",
            b"[]",
            QUESTION | {"way": "khac"},
            QUESTION | {"model": "../x"},
            QUESTION | {"rules": ""},
            QUESTION | {"turns": []},
            QUESTION | {"turns": [turn | {"role": "system"}]},
            QUESTION | {"turns": [turn | {"text": "a" * 200_001}]},
            QUESTION | {"turns": ["x"]},
            QUESTION | {"turns": [turn | {"image": "https://x.example/a.jpg"}]},
            QUESTION | {"turns": [turn | {"image": "data:image/svg+xml;base64,AAAA"}]},
            QUESTION | {"turns": [turn | {"image": "data:image/jpeg;base64,AAAA"}] * 4},
            QUESTION | {"turns": [{"role": "call", "id": "a b", "name": "x", "arguments": "{}"}]},
            QUESTION | {"turns": [{"role": "result", "id": "a", "text": 5}]},
            QUESTION | {"tools": [{"name": "x", "description": "y"}]},
            QUESTION | {"tools": [{"name": "x y", "description": "y", "parameters": {}}]},
        ):
            with self.subTest(str(data)[:60]):
                self.assertEqual(self.post("/ask", data)[0], 400)
        for key in ("", "ab", "zz" * 32):
            self.assertEqual(self.post("/state", {}, key)[0], 400)
