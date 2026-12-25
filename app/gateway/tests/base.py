import json
import time
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from gateway import chatgpt
from gateway.net import AiError
from gateway.server import Gateway

from .fake import FakeOpenAI, jwt

KEY, OTHER = b"k" * 32, b"o" * 32
ABOUT = {chatgpt.AUTH_CLAIM: {"chatgpt_account_id": "acc-1", "chatgpt_plan_type": "plus"}}
QUESTION = {
    "way": "chatgpt",
    "model": "gpt-thu",
    "rules": "Trả lời ngắn",
    "turns": [{"role": "user", "text": "Vì sao?"}],
}
TOOL = {"name": "tim", "description": "Tìm", "parameters": {"type": "object"}}
IMAGE = "data:image/jpeg;base64,AAAA"
TURNS = [
    {"role": "user", "text": "Xem ảnh", "image": IMAGE},
    {"role": "assistant", "text": "Để em tìm"},
    {"role": "call", "id": "b1", "name": "tim", "arguments": '{"cau": "VPN"}'},
    {"role": "result", "id": "b1", "text": "Không thấy"},
]


def tokens(name, life=3600):
    return {
        "access_token": jwt(exp=time.time() + life, n=name),
        "refresh_token": f"refresh-{name}",
        "id_token": jwt(email=f"{name}@vi-du.example", **ABOUT),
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
            ("gateway.claude_code.is_there", lambda: False),
        ):
            patch = mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.gateway = Gateway(self.folder)

    def save(self, name="cu", life=3600, place="chatgpt"):
        self.gateway.vault.change(KEY, **{place: chatgpt.tokens_from(tokens(name, life))})

    def state(self, slot="main"):
        """Tài khoản ChatGPT ở một chỗ. Đang chờ đăng nhập thì là lần đăng nhập đó."""
        state = self.gateway.state(KEY, {})
        found = state["slots"].get("chatgpt", {}).get(slot)
        return state["signing"] or found or {"state": "off"}

    def connect(self, **more):
        return self.gateway.connect(KEY, {"way": "chatgpt"} | more)["signing"]

    def ask(self, **changes):
        return list(self.gateway.ask(KEY, QUESTION | changes))

    def fails(self, kind, **changes):
        with self.assertRaises(AiError) as caught:
            self.ask(**changes)
        self.assertEqual(caught.exception.kind, kind)
        return caught.exception

    def assertHidden(self, secret, value):  # noqa: N802
        self.assertNotIn(secret, json.dumps(value))
