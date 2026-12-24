"""Duyệt hoàn tác, khôi phục. Chỉ container cong gọi được: mở được file cấu hình, có khoá ký."""

from django.db import transaction

from audit.log import record
from audit.models import AuditEvent
from configs import files
from configs.devices import Platform
from playbooks.rules import Level
from runs import grants, seal
from runs.plan import PLATFORMS

from . import pack, reverse
from .models import Rollback

MINUTES = 15


class Unready(Exception):
    """Chưa đủ thứ cần để làm. Nội dung hiện cho người dùng."""


def text_of(copy):
    return files.read(copy).decode("utf-8", "replace")


@transaction.atomic
def submit_undo(entry, user, login):
    before, after = entry.before, entry.after
    key = pack.new_key()
    old, new = text_of(before), text_of(after)
    extra = {pack.KEY: key, pack.GOAL: pack.mark(key, before.platform, old)}
    extra[pack.NOW] = pack.mark(key, after.platform, new)
    if after.platform != Platform.MIKROTIK:
        plan = reverse.build(after.platform, old, new)
        if not plan.commands:
            raise Unready("Không soạn được lệnh hoàn tác từ hai bản này")
        extra[pack.COMMANDS] = "\x00".join(plan.commands)
    return _save(Rollback.Kind.UNDO, before, user, login, extra, entry=entry)


@transaction.atomic
def submit_restore(copy, user, login):
    data, password = files.read_restore(copy)
    key = pack.new_key()
    extra = {pack.KEY: key, pack.FILE_PASSWORD: password}
    row = _save(Rollback.Kind.RESTORE, copy, user, login, extra)
    pack.put_file(row, key, data)
    return row


def _save(kind, copy, user, login, extra, entry=None):
    device = copy.device
    grant = grants.give(user, login, [device], Level.CHANGE, MINUTES, extra)
    row = Rollback(
        kind=kind,
        device=device,
        platform=PLATFORMS[copy.platform],
        entry=entry,
        copy=copy,
        copy_taken_at=copy.taken_at,
        grant=grant,
        user=user,
    )
    row.signature = seal.sign("dua-ve", row.facts)
    row.save()
    record(AuditEvent.Action.RUN, f"Duyệt: {row}", obj=row)
    return row
