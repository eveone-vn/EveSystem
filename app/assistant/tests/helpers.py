import json
import threading
import time
from tempfile import TemporaryDirectory
from unittest import mock

from django.test import override_settings

from assistant import client, runner
from assistant.models import AiSettings, Ask, Way
from gateway import chatgpt
from gateway.server import make_server
from gateway.tests.fake import FakeOpenAI, jwt, said
from inventory.tests.test_devices import InventoryTestCase

API_KEY = "sk-" + "thu" * 10


class AssistantTestCase(InventoryTestCase):
    """Chạy cổng AI thật, chỉ có OpenAI là giả."""

    def setUp(self):
        super().setUp()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.openai = FakeOpenAI()
        for target, value in (
            ("gateway.net._open", self.openai.open),
            ("gateway.chatgpt.SHORTEST_WAIT", 0.01),
        ):
            patch = mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.server = make_server(folder.name, ("127.0.0.1", 0))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        url = f"http://127.0.0.1:{self.server.server_port}"
        settings = override_settings(AI_GATEWAY_URL=url)
        settings.enable()
        self.addCleanup(settings.disable)

    @property
    def gateway(self):
        return self.server.RequestHandlerClass.gateway

    def connect(self):
        """Như vừa đăng nhập xong gói ChatGPT."""
        tokens = {
            "access_token": jwt(exp=time.time() + 3600),
            "refresh_token": "refresh-thu",
            "id_token": jwt(**{chatgpt.AUTH_CLAIM: {"chatgpt_plan_type": "plus"}}),
        }
        key = bytes.fromhex(client._key())
        self.gateway.vault.change(key, chatgpt=chatgpt.tokens_from(tokens))
        self.models("gpt-goi")

    def models(self, *names):
        rows = [{"slug": name} for name in names]
        self.openai.will(f"models?client_version={chatgpt.CLIENT_VERSION}", 200, {"models": rows})

    def pay(self, **values):
        """Chuyển sang dùng API key."""
        client.call("save_key", way="openai", value=API_KEY)
        setup = AiSettings.load()
        setup.way = Way.OPENAI
        for name, value in values.items():
            setattr(setup, name, value)
        setup.save()

    def will_say(self, *texts, **more):
        texts = [t if isinstance(t, str) else json.dumps(t, ensure_ascii=False) for t in texts]
        self.openai.answers.pop("/responses", None)
        self.openai.will("/responses", 200, said(*texts, **more))

    def start(self, job="giai-thich", **data):
        page = self.client.post(f"/hoi-ai?viec={job}", data or {"text": "Lỗi thử"})
        self.assertEqual(page.status_code, 302, page.content.decode()[:3000])
        return Ask.objects.latest("pk")

    def send(self, ask):
        page = self.client.get(f"/hoi-ai/{ask.pk}")
        self.client.post(f"/hoi-ai/{ask.pk}/gui", {"ban": page.context["seen"]})

    def run_all(self):
        runner.tick()

    def finish(self, ask):
        self.send(ask)
        self.run_all()
        ask.refresh_from_db()
        return ask

    def sent(self):
        """Nội dung đã tới OpenAI ở lần hỏi cuối."""
        url, headers, body = [c for c in self.openai.calls if c[0].endswith("/responses")][-1]
        return url, headers, body
