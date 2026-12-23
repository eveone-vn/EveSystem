from unittest import mock

from delivery.models import DeliverySettings
from delivery.senders import SendError


def declare(**fields):
    """Khai báo đủ Zalo, email, Healthchecks.io."""
    values = {"chat_kind": "zalo", "zalo_chat": "chat-1", "mail_user": "eve@example.com"}
    setup = DeliverySettings(pk=1, **(values | {"mail_to": "a@example.com"} | fields))
    for name in DeliverySettings.SECRETS:
        setup.set_secret(name, f"khoa-{name}")
    setup.save()
    return setup


class FakeInternet:
    """Thay các hàm gọi ra ngoài. broken: kênh nào đang lỗi, kèm câu báo lỗi."""

    def __init__(self, test):
        self.chats, self.mails, self.pings, self.broken = [], [], 0, {}
        for name in ("send_chat", "send_mail", "ping"):
            patch = mock.patch(f"delivery.senders.{name}", getattr(self, name))
            patch.start()
            test.addCleanup(patch.stop)

    def _check(self, name):
        if name in self.broken:
            raise SendError(self.broken[name])

    def send_chat(self, setup, text):
        self._check("chat")
        self.chats.append(text)

    def send_mail(self, setup, subject, text, files=(), to=None):
        self._check("mail")
        self.mails.append(subject)
        self.files, self.to = files, to

    def ping(self, setup):
        self._check("ping")
        self.pings += 1
