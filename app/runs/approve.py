"""Duyệt chạy một kịch bản. Chỉ container cong gọi được, vì phải ký bằng khoá trong kho."""

from audit.log import record
from audit.models import AuditEvent
from playbooks.rules import Level

from . import plan, seal
from .models import Run


def submit(version, values, picked, grant, *, change=None, from_ai=False):
    """Ghi yêu cầu chạy kèm chữ ký. picked: danh sách Choice đã được chọn."""
    devices = [(choice.device, choice.platform) for choice in picked]
    run = plan.ask(
        version,
        values,
        devices,
        user=grant.user,
        grant=grant,
        change=change,
        from_ai=from_ai,
        signer=_sign,
    )
    names = ", ".join(choice.device.name for choice in picked)
    record(AuditEvent.Action.RUN, f"Duyệt chạy {version} trên {names}", obj=run)
    return run


def submit_undo(target, grant):
    """Yêu cầu hoàn tác một thiết bị của lần chạy cũ."""
    old = target.run
    run = plan.ask(
        old.version,
        old.values,
        [(target.device, target.platform)],
        kind=Run.Kind.UNDO,
        undo_of=target,
        level=Level.CHANGE,
        user=grant.user,
        grant=grant,
        change=old.change,
        signer=_sign,
    )
    record(AuditEvent.Action.RUN, f"Duyệt {run} trên {target.device}", obj=run)
    return run


def _sign(run):
    Run.objects.filter(pk=run.pk).update(signature=seal.sign("chay", run.facts))
