from unittest import mock

from vault.client import Client, VaultProblem


class FakeVault:
    """Kho giả trong bộ nhớ. is_down: kho không trả lời."""

    def __init__(self, case):
        self.data, self.is_down, self.reads = {}, False, 0
        self.tickets, self.made = {}, 0
        names = ("put", "get", "drop", "new_ticket", "ticket_put", "ticket_get", "ticket_drop")
        for name in names:
            case.enterContext(mock.patch.object(Client, name, getattr(self, name)))

    def _check(self):
        if self.is_down:
            raise VaultProblem("Kho mật khẩu không trả lời")

    def put(self, path, value, only_new=False):
        self._check()
        if only_new and path in self.data:
            return False
        self.data[path] = value
        return True

    def get(self, path):
        self._check()
        self.reads += 1
        return self.data.get(path)

    def drop(self, path):
        self._check()
        self.data.pop(path, None)

    def new_ticket(self, seconds):
        self._check()
        self.made += 1
        self.tickets[f"phieu-{self.made}"] = {}
        return f"phieu-{self.made}"

    def ticket_put(self, ticket, path, value):
        self._check()
        self.tickets[ticket][path] = value

    def ticket_get(self, ticket, path):
        self._check()
        return self.tickets.get(ticket, {}).get(path)

    def ticket_drop(self, ticket):
        self._check()
        self.tickets.pop(ticket, None)
