from unittest import mock

from vault.client import Client, VaultProblem


class FakeVault:
    """Kho giả trong bộ nhớ. is_down: kho không trả lời."""

    def __init__(self, case):
        self.data, self.is_down, self.reads = {}, False, 0
        for name in ("put", "get", "drop"):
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
