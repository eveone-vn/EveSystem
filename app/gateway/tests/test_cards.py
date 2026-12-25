"""Mười ba thẻ: nhiều key, nhiều tài khoản, đăng nhập qua trình duyệt, cổng tương thích."""

import base64
import hashlib
import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from gateway import chatgpt, net
from gateway.net import AiError
from gateway.server import BadRequest

from .base import KEY, TOOL, TURNS, Base, tokens
from .fake import claude_said, deepseek_said, said


class BrowserTests(Base):
    """Đăng nhập ChatGPT trên trình duyệt: chép địa chỉ cuối dán vào EveSystem."""

    def begin(self, slot="main"):
        shown = self.connect(how="browser", slot=slot)
        asked = parse_qs(urlsplit(shown["link"]).query)
        self.assertEqual(asked["code_challenge_method"], ["S256"])
        return asked["state"][0], asked["code_challenge"][0]

    def paste(self, text):
        return self.gateway.finish(KEY, {"text": text})

    def test_paste_the_address(self):
        state, challenge = self.begin("phu12345")
        self.openai.will("/oauth/token", 200, tokens("moi"))
        self.paste(f"{chatgpt.HOME}?code=abcdefgh&state={state}")
        self.assertEqual(self.state("phu12345")["state"], "on")
        self.assertEqual(self.state("phu12345")["email"], "moi@vi-du.example")
        self.assertNotIn("main", self.gateway.state(KEY, {})["slots"]["chatgpt"])
        sent = self.openai.calls[-1][2]
        self.assertEqual((sent["code"], sent["redirect_uri"]), (["abcdefgh"], [chatgpt.HOME]))
        digest = hashlib.sha256(sent["code_verifier"][0].encode()).digest()
        self.assertEqual(base64.urlsafe_b64encode(digest).decode().rstrip("="), challenge)

    def test_wrong_paste_can_be_tried_again(self):
        state, _ = self.begin()
        home = chatgpt.HOME
        for text in (
            "abc",
            "hai chữ",
            home,
            f"{home}?code=abcdefgh&state=khac",
            f"{home}?error=access_denied&state=khac",
            f"{home}?state={state}",
        ):
            with self.subTest(text), self.assertRaises(AiError):
                self.paste(text)
        self.assertEqual(self.state()["state"], "waiting")
        self.assertEqual(self.openai.calls, [])
        with self.assertRaises(AiError):
            self.paste(f"{home}?error=access_denied&state={state}")
        self.assertEqual(self.state()["state"], "ended")
        with self.assertRaises(AiError):
            self.paste(f"{home}?code=abcdefgh&state={state}")

    def test_too_late(self):
        self.begin()
        with mock.patch("gateway.chatgpt.SESSION", -1):
            self.assertIn("quá 15 phút", self.state()["reason"])


class SlotTests(Base):
    ONE, TWO = "sk-proj-" + "a" * 30, "sk-proj-" + "b" * 26 + "cuoi"

    def check(self, **data):
        return self.gateway.check(KEY, data)

    def will_accept(self):
        rows = [{"id": "gpt-6.2-sol"}, {"id": "tts-1"}]
        self.openai.will("api.openai.com/v1/models", 200, {"data": rows})
        self.openai.will("api.openai.com/v1/responses", 200, said("OK"))

    def test_key_is_saved_only_when_it_works(self):
        self.openai.will("api.openai.com/v1/models", 401, {})
        with self.assertRaises(AiError):
            self.check(way="openai", value=self.ONE)
        self.assertEqual(self.gateway.state(KEY, {})["slots"], {})
        self.openai.answers.clear()
        self.will_accept()
        answer = self.check(way="openai", value=self.ONE)
        self.assertEqual(answer["slots"], {"openai": {"main": {"last4": "aaaa"}}})
        self.assertEqual(answer["models"], [["gpt-6.2-sol", None]])
        self.assertHidden(self.ONE, answer)
        _, headers, sent = self.openai.calls[-1]
        self.assertEqual(headers["Authorization"], f"Bearer {self.ONE}")
        self.assertEqual(sent["max_output_tokens"], 64)

    def test_default_model_that_is_gone(self):
        names = ("gemini-2.5-flash", "gemini-3-flash-lite", "gemini-3.5-flash", "gemini-9-pro")
        self.openai.will("/openai/models", 200, {"data": [{"id": name} for name in names]})
        self.openai.will("/chat/completions", 404, {})
        self.openai.will("/chat/completions", 200, deepseek_said("OK"))
        answer = self.check(way="gemini", value="AIza" + "a" * 30)
        self.assertEqual(answer["model"], "gemini-3.5-flash")

    def test_key_without_money_is_not_saved(self):
        self.openai.will("api.openai.com/v1/models", 200, {"data": [{"id": "gpt-6.2-sol"}]})
        self.openai.will("/responses", 429, {"error": {"code": "insufficient_quota"}})
        with self.assertRaises(AiError) as caught:
            self.check(way="openai", value=self.ONE)
        self.assertEqual(caught.exception.kind, "limit")
        self.assertEqual(self.gateway.state(KEY, {})["slots"], {})

    def test_model_that_only_thinks_still_proves_the_key(self):
        self.will_accept()
        self.openai.answers["api.openai.com/v1/responses"] = [(200, said(), None)]
        self.assertIn("openai", self.check(way="openai", value=self.ONE)["slots"])

    def test_each_slot_uses_its_own_key(self):
        self.will_accept()
        self.check(way="openai", value=self.ONE)
        self.check(way="openai", slot="phu12345", value=self.TWO)
        self.ask(way="openai", slot="phu12345")
        self.assertEqual(self.openai.calls[-1][1]["Authorization"], f"Bearer {self.TWO}")
        self.ask(way="openai")
        self.assertEqual(self.openai.calls[-1][1]["Authorization"], f"Bearer {self.ONE}")
        self.assertEqual(self.openai.calls[-1][2]["max_output_tokens"], net.MOST_TOKENS)
        slots = self.gateway.disconnect(KEY, {"way": "openai"})["slots"]
        self.assertEqual(slots, {"openai": {"phu12345": {"last4": "cuoi"}}})
        self.fails("auth", way="openai")

    def test_accounts_have_their_own_limit(self):
        self.save()
        self.save("hai", place="chatgpt.phu12345")
        self.openai.will("/codex/responses", 429, {"error": {"resets_in_seconds": 60}})
        self.fails("limit")
        self.assertTrue(self.state()["limited_until"])
        self.assertFalse(self.state("phu12345")["limited_until"])

    def test_effort(self):
        self.save()
        self.openai.will("/codex/responses", 200, said("ừ"))
        self.ask(effort="high")
        self.assertEqual(self.openai.calls[-1][2]["reasoning"], {"effort": "high"})
        self.ask()
        self.assertNotIn("reasoning", self.openai.calls[-1][2])

    def test_odd_places_are_refused(self):
        for data in (
            {"way": "khac"},
            {"way": 5},
            {"way": "openai", "slot": "../../x"},
            {"way": "openai", "slot": "MAIN1234"},
            {"way": "ollama", "slot": "phu12345"},
            {"way": "chatgpt", "value": self.ONE},
        ):
            with self.subTest(data), self.assertRaises(BadRequest):
                self.gateway.check(KEY, data)

    def test_odd_keys_are_refused(self):
        for bad in ("sk-ant-" + "a" * 30, "khac-" + "a" * 30, "sk-ngan", self.ONE + "\n", 5, None):
            with self.subTest(bad), self.assertRaises(AiError):
                self.gateway._save(KEY, {"way": "openai"}, bad)
        self.assertEqual(self.gateway.state(KEY, {})["slots"], {})

    def test_key_of_the_old_version_still_works(self):
        self.gateway.vault.change(KEY, deepseek="sk-" + "b" * 32)
        self.assertEqual(self.gateway.state(KEY, {})["slots"]["deepseek"]["main"]["last4"], "bbbb")


class BridgeTests(Base):
    """Cổng tương thích: địa chỉ do quản trị viên nhập."""

    INSIDE = "http://10.0.0.5:8000/v1"

    def test_works_without_a_list_when_a_model_is_named(self):
        self.openai.will("/v1/models", 404, {})
        self.openai.will("/v1/chat/completions", 200, deepseek_said("OK"))
        data = {"way": "openai_compat", "address": self.INSIDE}
        with self.assertRaises(AiError):
            self.gateway.check(KEY, data)
        answer = self.gateway.check(KEY, data | {"model": "ten-model"})
        self.assertEqual((answer["model"], answer["models"]), ("ten-model", []))
        self.assertNotIn("Authorization", self.openai.calls[-1][1])

    def test_anthropic_style(self):
        self.openai.will("/v1/models?limit=200", 200, {"data": [{"id": "claude-x"}]})
        self.openai.will("/v1/messages", 200, claude_said("OK"))
        data = {"way": "anthropic_compat", "address": self.INSIDE, "value": "khoa-cua-cong"}
        self.assertEqual(self.gateway.check(KEY, data)["model"], "claude-x")
        self.assertEqual(self.openai.calls[-1][0], "http://10.0.0.5:8000/v1/messages")
        self.assertEqual(self.openai.calls[-1][1]["Authorization"], "Bearer khoa-cua-cong")

    def test_strange_addresses(self):
        for address in (
            None,
            "http://vi-du.example/v1",
            "https://localhost/v1",
            "https://8.8.8.8/v1",
            "http://127.0.0.1:80",
            "http://169.254.169.254:80",
            "https://vi-du.example:8443/v1",
            "https://a:b@vi-du.example/v1",
            "https://vi-du.example/v1?x=1",
            "file:///etc/passwd",
        ):
            with self.subTest(address), self.assertRaises(AiError):
                self.gateway.models(KEY, {"way": "openai_compat", "address": address})
        self.assertEqual(self.openai.calls, [])

    def test_name_that_points_inside_is_refused(self):
        inside = [(2, 1, 6, "", ("192.168.1.1", 443))]
        data = {"way": "openai_compat", "address": "https://vi-du.example/v1"}
        with (
            mock.patch("gateway.addresses.socket.getaddrinfo", return_value=inside),
            self.assertRaises(AiError) as caught,
        ):
            self.gateway.models(KEY, data)
        self.assertIn("nội bộ", caught.exception.text)


class CompatMakerTests(Base):
    """OpenRouter, Gemini, Groq: cùng khuôn, khác vài trường."""

    def ask_it(self, way, model, **more):
        self.gateway.vault.change(KEY, **{way: "khoa-" + "a" * 30})
        self.openai.will("/chat/completions", 200, deepseek_said("ừ"))
        self.ask(way=way, model=model, **more)
        return self.openai.calls[-1]

    def test_addresses_and_effort(self):
        url, _, sent = self.ask_it("openrouter", "a/b", effort="high")
        self.assertEqual(url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(sent["reasoning"], {"effort": "high"})
        url, _, sent = self.ask_it("gemini", "gemini-3-pro", turns=TURNS, tools=[TOOL])
        self.assertIn("generativelanguage.googleapis.com", url)
        self.assertIn("google", sent["messages"][2]["tool_calls"][0]["extra_content"])
        _, _, sent = self.ask_it("groq", "openai/gpt-oss-120b", effort="low")
        self.assertEqual(sent["reasoning_effort"], "low")

    def test_prices_come_from_openrouter(self):
        self.gateway.vault.change(KEY, openrouter="sk-or-" + "a" * 30)
        rows = [
            {"id": "a/b", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
            {"id": "a/c", "pricing": {"prompt": "-1", "completion": "-1"}},
            {"id": "<script>"},
        ]
        self.openai.will("openrouter.ai/api/v1/models", 200, {"data": rows})
        self.assertEqual(
            self.gateway.models(KEY, {"way": "openrouter"}),
            {"models": [["a/b", [1.0, 2.0]], ["a/c", None]]},
        )


class ClaudeCodeTests(Base):
    """Phía cổng AI của thẻ Claude Code. Hộp Claude Code thử riêng ở test_claude_box.py."""

    TOKEN = "sk-ant-oat01-" + "t" * 40

    def test_sign_in_then_ask(self):
        self.openai.will("/start", 200, {"id": "x", "link": "https://claude.com/oauth?a=1"})
        shown = self.gateway.connect(KEY, {"way": "claude_code"})["signing"]
        self.assertEqual((shown["state"], shown["way"]), ("waiting", "claude_code"))
        self.openai.will("/finish", 200, {"error": {"kind": "refused", "text": "Mã sai"}})
        with self.assertRaises(AiError):
            self.gateway.finish(KEY, {"text": "ma-sai"})
        self.openai.answers["/finish"] = [(200, {"token": self.TOKEN}, None)]
        state = self.gateway.finish(KEY, {"text": " ma-dung "})
        self.assertEqual(self.openai.calls[-1][2], {"id": "x", "code": "ma-dung"})
        self.assertIsNone(state["signing"])
        about = state["slots"]["claude_code"]["main"]
        self.assertGreater(about["until"], time.time() + 360 * 86400)
        self.assertHidden(self.TOKEN, state)
        rows = [{"text": "ừ"}, {"done": {"in": 5, "out": 1}}]
        self.openai.will("/ask", 200, b"".join(json.dumps(row).encode() + b"\n" for row in rows))
        self.assertEqual(self.ask(way="claude_code", model="claude-opus-5-6")[0], {"text": "ừ"})
        self.assertEqual(self.openai.calls[-1][2]["token"], self.TOKEN)

    def test_box_is_off(self):
        with self.assertRaises(AiError) as caught:
            self.gateway.connect(KEY, {"way": "claude_code"})
        self.assertIn("COMPOSE_PROFILES", caught.exception.text)
        self.assertFalse(self.gateway.state(KEY, {})["claude_box"])
