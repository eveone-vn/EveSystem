"""Tạo việc khi kế hoạch tới hạn.

Bộ chạy nền gọi mỗi 10 phút. Máy tắt nhiều ngày thì mỗi lần đã lỡ được tạo thành một việc.
Cơ sở dữ liệu chặn hai việc cùng kế hoạch, cùng ngày tới hạn.
"""

import logging

from django.db import transaction
from django.utils import timezone

from work.models import Task

from .models import Plan

log = logging.getLogger("eve.plans")


@transaction.atomic
def run_plan(pk, today=None):
    """Trả về số việc vừa tạo."""
    today = today or timezone.localdate()
    plan = (
        Plan.objects.select_for_update(of=("self",))
        .select_related("device__site", "site", "procedure", "owner", "assignee")
        .get(pk=pk)
    )
    made = 0
    while plan.is_active and plan.next_on <= today:
        exists = Task.objects.filter(plan=plan, plan_day=plan.next_on).exists()
        if not exists and not plan.is_waiting:
            task = Task.objects.create(
                kind=plan.kind,
                title=plan.name,
                device=plan.device,
                site=plan.device.site if plan.device else plan.site,
                assignee=plan.assignee,
                giver=plan.owner,
                due_on=plan.next_on,
                plan=plan,
                plan_day=plan.next_on,
            )
            if plan.procedure:
                task.copy_steps(plan.procedure.current)
            made += 1
        plan.move_after(plan.next_on)
    plan.save()
    return made


def run_due(today=None):
    """Một kế hoạch lỗi không làm dừng kế hoạch khác, nhưng vẫn báo lỗi để hiện ở nhật ký."""
    today = today or timezone.localdate()
    failed = []
    for pk in Plan.objects.filter(is_active=True, next_on__lte=today).values_list("pk", flat=True):
        try:
            run_plan(pk, today)
        except Exception:
            log.exception("Không tạo được việc cho kế hoạch %s", pk)
            failed.append(pk)
    if failed:
        raise RuntimeError(f"{len(failed)} kế hoạch chưa tạo được việc")
