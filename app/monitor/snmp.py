"""Mật khẩu cho snmp_exporter, địa chỉ hỏi snmp_exporter, blackbox_exporter."""

import json
import logging
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

from accounts.seal import SealBroken
from vault.client import SecretLost, VaultProblem

from .models import SnmpAccount

log = logging.getLogger("eve.monitor")

AUTH_FILE = "bo-mat-khau.yml"


def _auth(account, secret):
    if account.is_v3:
        return {
            "version": 3,
            "security_level": "authPriv",
            "username": account.username,
            "auth_protocol": account.auth_protocol,
            "password": secret(account, "auth"),
            "priv_protocol": account.priv_protocol,
            "priv_password": secret(account, "priv"),
        }
    return {"version": 2, "community": secret(account, "community")}


def auth_text(secret=SnmpAccount.secret):
    """Nội dung file mật khẩu. secret: hàm đọc mật khẩu của một bộ.

    JSON cũng là YAML hợp lệ, nhờ vậy ký tự lạ trong mật khẩu không làm hỏng file.
    """
    auths = {}
    for account in SnmpAccount.objects.filter(is_lost=False).order_by("pk"):
        try:
            auths[account.export_name] = _auth(account, secret)
        except (SealBroken, SecretLost):
            log.warning("Không lấy được bộ mật khẩu SNMP %s, phải nhập lại", account.name)
            SnmpAccount.objects.filter(pk=account.pk).update(is_lost=True)
    return json.dumps({"auths": auths})


class AuthFile:
    """Ghi mật khẩu cho snmp_exporter đọc. Thư mục này nằm trong RAM, tắt máy là mất."""

    def __init__(self):
        self.loaded = None
        self.known = {}

    def _secret(self, account, name):
        """Chỉ hỏi kho khi mật khẩu vừa đổi, nhật ký của kho không bị đầy vì hỏi 15 giây một lần."""
        at = getattr(account, f"{name}_at")
        if at is None:
            return account.secret(name)
        key = (account.pk, name, at)
        if key not in self.known:
            self.known[key] = account.secret(name)
        return self.known[key]

    def sync(self):
        """Trả về True khi snmp_exporter vừa nạp mật khẩu mới."""
        try:
            text = auth_text(self._secret)
        except VaultProblem as problem:
            # snmp_exporter vẫn dùng mật khẩu đã nạp, lượt sau thử lại.
            log.warning("Chưa đọc được mật khẩu SNMP: %s", problem)
            return False
        if text == self.loaded:
            return False
        path = settings.SNMP_SECRET_DIR / AUTH_FILE
        draft = path.with_suffix(".tam")
        draft.touch(mode=0o600)
        draft.write_text(text)
        draft.replace(path)
        request = Request(f"{settings.SNMP_EXPORTER_URL}/-/reload", method="POST")  # noqa: S310
        try:
            with urlopen(request, timeout=10):  # noqa: S310 (địa chỉ cố định trong cấu hình)
                pass
        except (OSError, HTTPException) as error:
            # snmp_exporter tự đọc file khi khởi động, lượt sau thử lại.
            log.warning("snmp_exporter chưa nạp mật khẩu mới: %s", type(error).__name__)
            return False
        self.loaded = text
        return True


def snmp_url(address, account, modules):
    query = urlencode({"target": address, "auth": account.export_name, "module": ",".join(modules)})
    return f"{settings.SNMP_EXPORTER_URL}/snmp?{query}"


def ping_url(address):
    return f"{settings.BLACKBOX_URL}/probe?{urlencode({'target': address, 'module': 'ping'})}"


def agent_url(address):
    query = {"target": f"https://{address}/metrics", "module": "agent", "debug": "true"}
    return f"{settings.BLACKBOX_URL}/probe?{urlencode(query)}"
