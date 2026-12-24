import json
import threading
import time
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from gateway import chatgpt, net, openai_key, responses
from gateway.net import AiError
from gateway.server import Gateway, make_server
from gateway.vault import Vault

from .fake import FakeOpenAI, jwt, said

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
        self.openai.will("/codex/responses", 200, said("a" * (responses.LONGEST_ANSWER + 1)))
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
                self.gateway.save_key(KEY, {"value": bad})
        self.fails("auth", way="openai")
        state = self.gateway.save_key(KEY, {"value": key})
        self.assertEqual(state["openai"], {"state": "on"})
        self.openai.will("api.openai.com/v1/responses", 200, said("ừ"))
        self.assertEqual(self.ask(way="openai")[0], {"text": "ừ"})
        _, headers, sent = self.openai.calls[-1]
        self.assertEqual(headers["Authorization"], f"Bearer {key}")
        self.assertEqual(sent["max_output_tokens"], openai_key.MOST_TOKENS)
        self.assertEqual(self.gateway.save_key(KEY, {"value": ""})["openai"], {"state": "off"})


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
        ):
            with self.subTest(str(data)[:60]):
                self.assertEqual(self.post("/ask", data)[0], 400)
        for key in ("", "ab", "zz" * 32):
            self.assertEqual(self.post("/state", {}, key)[0], 400)
