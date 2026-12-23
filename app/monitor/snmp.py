"""Mật khẩu cho snmp_exporter, địa chỉ hỏi snmp_exporter, blackbox_exporter."""

import json
import logging
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

from accounts.seal import SealBroken

from .models import SnmpAccount

log = logging.getLogger("eve.monitor")

AUTH_FILE = "bo-mat-khau.yml"


def _auth(account):
    if account.is_v3:
        return {
            "version": 3,
            "security_level": "authPriv",
            "username": account.username,
            "auth_protocol": account.auth_protocol,
            "password": account.secret("auth"),
            "priv_protocol": account.priv_protocol,
            "priv_password": account.secret("priv"),
        }
    return {"version": 2, "community": account.secret("community")}


def auth_text():
    """Nội dung file mật khẩu.

    JSON cũng là YAML hợp lệ, nhờ vậy ký tự lạ trong mật khẩu không làm hỏng file.
    """
    auths = {}
    for account in SnmpAccount.objects.order_by("pk"):
        try:
            auths[account.export_name] = _auth(account)
        except SealBroken:
            log.warning("Không giải mã được bộ mật khẩu SNMP %s", account.name)
    return json.dumps({"auths": auths})


class AuthFile:
    """Ghi mật khẩu cho snmp_exporter đọc. Thư mục này nằm trong RAM, tắt máy là mất."""

    def __init__(self):
        self.loaded = None

    def sync(self):
        """Trả về True khi snmp_exporter vừa nạp mật khẩu mới."""
        text = auth_text()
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
