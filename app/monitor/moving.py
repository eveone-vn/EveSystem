"""Chuyển mật khẩu SNMP của v0.1.1 từ cơ sở dữ liệu vào kho OpenBao.

Container canh-bao chạy, vì chỉ nơi này vừa ghi vừa đọc lại được để đối chiếu.
"""

import logging
from datetime import timedelta

from accounts.seal import SealBroken
from audit.log import record
from audit.models import AuditEvent
from vault.client import VaultProblem, vault

from .models import SnmpAccount

log = logging.getLogger("eve.monitor")
KEEP = timedelta(days=7)
# Mục mà kho đang giữ giá trị khác. Có thể vì vừa có người đổi, chờ thêm một lượt rồi mới xét lại.
waiting = set()


def _move(account, name, now):
    value, path = account.old_secret(name), account.path(name)
    # Lượt sau vẫn thấy chưa chuyển thì kho đang giữ bản thừa từ trước khi khôi phục, ghi đè.
    vault().put(path, value, only_new=path not in waiting)
    if vault().get(path) != value:
        waiting.add(path)
        return
    waiting.discard(path)
    rows = SnmpAccount.objects.filter(pk=account.pk, **{f"{name}_at": None})
    if rows.update(**{f"{name}_at": now}):
        what = f"Chuyển {account.LABELS[name]} của bộ {account} vào kho mật khẩu"
        record(AuditEvent.Action.UPDATE, what, obj=account)


def _drop_old(account, name):
    """Chỉ xoá bản cũ khi chắc chắn kho còn bản mới."""
    if vault().get(account.path(name)) is not None:
        SnmpAccount.objects.filter(pk=account.pk).update(**{f"sealed_{name}": ""})
        log.info("Đã xoá bản mật khẩu SNMP cũ của %s", account)


def run(now):
    for account in SnmpAccount.objects.filter(is_lost=False).exclude(
        sealed_auth="", sealed_priv="", sealed_community=""
    ):
        for name in account.SECRETS:
            if not getattr(account, f"sealed_{name}"):
                continue
            at = getattr(account, f"{name}_at")
            try:
                if at is None:
                    _move(account, name, now)
                elif now - at >= KEEP:
                    _drop_old(account, name)
            except SealBroken:
                pass  # Trang Mật khẩu SNMP đã báo phải nhập lại.
            except VaultProblem as problem:
                log.warning("Chưa chuyển được mật khẩu SNMP vào kho: %s", problem)
                return
