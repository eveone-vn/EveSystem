"""Đưa lộ trình vào Sổ việc: mỗi hạng mục một việc, có đụng tới thiết bị thì kèm phiếu nháp."""

from datetime import datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from changes.models import Change
from inventory.models import Site
from plans.models import Plan
from work.models import Task

from .items import STAGES
from .models import Made

RESTORE = "thu-khoi-phuc"
# Việc vừa xong mà tiêu chí chưa kịp cập nhật thì chưa tạo lại.
WAIT = timedelta(days=30)


def _is_live(row, now):
    if row.plan:
        return row.plan.is_active
    task = row.task
    return task is not None and (task.closed_at is None or now - task.closed_at < WAIT)


def made_for(site, now=None):
    """{mã hạng mục: việc đã tạo, còn hiệu lực}."""
    now = now or timezone.now()
    rows = Made.objects.filter(site=site).select_related("task", "change", "plan")
    return {row.item: row for row in rows if _is_live(row, now)}


def _change(item, task, due, user):
    start = timezone.make_aware(datetime.combine(due, time(20)))
    specs = "\n".join(f"- {spec}" for spec in item.specs)
    change = Change.objects.create(
        title=item.title[:200],
        task=task,
        reason=f"{item.why}\nYêu cầu:\n{specs}"[:2000],
        impact=item.risk[:2000],
        plan_start=start,
        plan_end=start + timedelta(hours=2),
        requester=user,
        approver=user,
        performer=user,
    )
    change.devices.set(item.devices)
    return change


@transaction.atomic
def make(study, user):
    """Trả về (số việc, số phiếu nháp, số kế hoạch) vừa tạo. Bấm lại thì chỉ tạo phần còn thiếu."""
    # Khoá địa điểm để hai người bấm cùng lúc không tạo trùng.
    site = Site.objects.select_for_update().get(pk=study.site.pk)
    have, today = made_for(site), timezone.localdate()
    tasks = changes = plans = 0
    for item in study.chosen:
        if item.key in have:
            continue
        due = today + timedelta(days=STAGES[item.stage][2])
        made = {"task": None, "change": None, "plan": None}
        if item.key == RESTORE:
            made["plan"] = Plan.objects.create(
                name=f"Thử khôi phục backup {site}"[:200],
                kind=Task.Kind.MAINTENANCE,
                site=site,
                cycle=Plan.Cycle.QUARTER,
                anchor=due,
                next_on=due,
                owner=user,
                assignee=user,
            )
            plans += 1
        else:
            device = item.devices[0] if len(item.devices) == 1 else None
            made["task"] = task = Task.objects.create(
                kind=Task.Kind.MAINTENANCE,
                title=f"{item.title} (đánh giá hệ thống {site})"[:200],
                device=device,
                site=site,
                assignee=user,
                giver=user,
                due_on=due,
            )
            tasks += 1
            if item.devices:
                made["change"] = _change(item, task, due, user)
                changes += 1
        Made.objects.update_or_create(site=site, item=item.key, defaults=made)
    return tasks, changes, plans
