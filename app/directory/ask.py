"""Nhận mật khẩu, giao việc cho container chay-lenh. Chỉ container cong gọi được.

Mật khẩu nằm trong một ngăn riêng của OpenBao: mở đúng một lần là mất, không mở thì 5 phút tự mất.
"""

import json

from django.db import transaction

from audit.log import record
from audit.models import AuditEvent
from runs import seal
from vault.client import SecretLost, vault

from .models import Check

SECONDS = int(Check.START_WITHIN.total_seconds())
SHELF = "ad"


def put_away(passwords, owner):
    """Cất mật khẩu, trả về mã đã khoá của ngăn. passwords: dict tên phần, mật khẩu."""
    ticket = vault().new_ticket(SECONDS, uses=2)  # một lần cất, một lần lấy
    vault().ticket_put(ticket, SHELF, json.dumps(passwords))
    return seal.lock(ticket, owner)


def take_out(token, owner):
    """Lấy ra đúng một lần. Lần thứ hai thì kho đã huỷ ngăn."""
    ticket = token and seal.unlock(token, owner)
    text = ticket and vault().ticket_get(ticket, SHELF)
    if not text:
        raise SecretLost
    return json.loads(text)


@transaction.atomic
def send(user, device, kind, settings, passwords):
    check = Check(device=device, user=user, kind=kind)
    check.settings = {"address": device.mgmt_ip} | settings
    check.token = put_away(passwords, check.pk)
    check.signature = seal.sign("ad", check.facts)
    check.save()
    record(AuditEvent.Action.RUN, f"{check.get_kind_display()} trên {device}", obj=check)
    return check
