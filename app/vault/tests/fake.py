from unittest import mock

from vault.client import Client, VaultProblem


class FakeVault:
    """Kho giả trong bộ nhớ. is_down: kho không trả lời."""

    def __init__(self, case):
        self.data, self.is_down, self.reads = {}, False, 0
        self.tickets, self.made, self.uses = {}, 0, {}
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

    def new_ticket(self, seconds, uses=0):
        self._check()
        self.made += 1
        self.tickets[f"phieu-{self.made}"] = {}
        self.uses[f"phieu-{self.made}"] = uses
        return f"phieu-{self.made}"

    def _use(self, ticket):
        """Ngăn có giới hạn số lần dùng thì lần cuối xong là mất."""
        if self.uses.get(ticket):
            self.uses[ticket] -= 1
            if not self.uses[ticket]:
                self.tickets.pop(ticket, None)

    def ticket_put(self, ticket, path, value):
        self._check()
        self.tickets[ticket][path] = value
        self._use(ticket)

    def ticket_get(self, ticket, path):
        self._check()
        value = self.tickets.get(ticket, {}).get(path)
        self._use(ticket)
        return value

    def ticket_drop(self, ticket):
        self._check()
        self.tickets.pop(ticket, None)
