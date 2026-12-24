"""Danh sách việc nền, cách quyết định việc nào tới hạn.

Mỗi việc tới hạn khi đã qua một khoảng thời gian kể từ lần thành công gần nhất.
Nhờ vậy máy tắt nhiều ngày rồi bật lại thì việc bị lỡ vẫn được chạy bù.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from django.core.management import call_command
from django.utils import timezone

from .models import JobRun

log = logging.getLogger("eve.jobs")

TICK = timedelta(minutes=10)
WORKER = "bo-chay-nen"


@dataclass(frozen=True)
class Job:
    name: str
    every: timedelta
    run: Callable[[], None]


def _drop_old_import_drafts():
    from inventory.models import ImportDraft

    ImportDraft.objects.filter(created_at__lt=timezone.now() - timedelta(days=1)).delete()


def _remove_expired_photos():
    from work.photos import remove_expired

    remove_expired()


def _create_due_tasks():
    from plans.runner import run_due as run_due_plans

    run_due_plans()


def _sync_brain():
    from brain.index import sync

    sync()


def _empty_brain_trash():
    from brain.index import remove_expired

    remove_expired()


def _drop_old_backup_results():
    from backups.inbox import drop_old

    drop_old()


def _drop_old_asks():
    from assistant.models import drop_old

    drop_old()


def _drop_old_chats():
    from chat.models import drop_old

    drop_old()


def _drop_old_scans():
    from scans.models import drop_old

    drop_old()


def _compare_patches():
    from security.findings import reopen_expired
    from security.patches import compare

    reopen_expired()
    compare()


def _plan_key_check():
    from vault.reminder import plan_key_check

    plan_key_check()


JOBS = [
    # Chạy mỗi nhịp 10 phút để việc tới hạn xuất hiện ngay sau nửa đêm hoặc sau khi bật máy.
    Job("tao-viec-dinh-ky", timedelta(0), _create_due_tasks),
    # Sửa ô Firmware xong thì mục trong Bảo mật đổi theo ngay ở nhịp kế tiếp.
    Job("so-ban-va", timedelta(0), _compare_patches),
    Job("xoa-anh-qua-han", timedelta(days=1), _remove_expired_photos),
    Job("xoa-ban-nhap-excel", timedelta(days=1), _drop_old_import_drafts),
    Job("doi-chieu-second-brain", timedelta(days=1), _sync_brain),
    Job("don-thung-rac-second-brain", timedelta(days=1), _empty_brain_trash),
    Job("xoa-ket-qua-backup-cu", timedelta(days=1), _drop_old_backup_results),
    Job("xoa-hoi-ai-cu", timedelta(days=1), _drop_old_asks),
    Job("xoa-tro-chuyen-cu", timedelta(days=1), _drop_old_chats),
    Job("xoa-lan-quet-cu", timedelta(days=1), _drop_old_scans),
    Job("nhac-khoa-kho", timedelta(hours=1), _plan_key_check),
    Job("don-phien-het-han", timedelta(days=1), lambda: call_command("clearsessions")),
]


def is_due(job, now):
    last = JobRun.objects.filter(name=job.name).values_list("last_success_at", flat=True).first()
    # Đồng hồ máy bị chỉnh lùi thì lần chạy cũ nằm ở tương lai, vẫn coi là tới hạn.
    return last is None or last > now or now - last >= job.every


def run_due(jobs=None, now=None):
    """Chạy mọi việc tới hạn. Một việc lỗi không làm dừng việc khác."""
    now = now or timezone.now()
    done = []
    for job in JOBS if jobs is None else jobs:
        if not is_due(job, now):
            continue
        try:
            job.run()
        except Exception as error:
            log.exception("Việc nền %s bị lỗi", job.name)
            JobRun.objects.update_or_create(
                name=job.name,
                defaults={"last_run_at": now, "last_error": type(error).__name__},
            )
        else:
            log.info("Việc nền %s đã xong", job.name)
            JobRun.objects.update_or_create(
                name=job.name,
                defaults={"last_run_at": now, "last_success_at": now, "last_error": ""},
            )
            done.append(job.name)
    return done


def beat(now=None):
    """Ghi lại lúc bộ chạy nền còn hoạt động."""
    now = now or timezone.now()
    JobRun.objects.update_or_create(
        name=WORKER, defaults={"last_run_at": now, "last_success_at": now}
    )


def worker_alive(now=None):
    now = now or timezone.now()
    return JobRun.objects.filter(
        name=WORKER, last_success_at__gte=now - 2 * TICK - timedelta(minutes=1)
    ).exists()
