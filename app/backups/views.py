import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.net import client_ip
from core.stats import stat

from .forms import JobForm, SourceForm
from .inbox import Refused, TooMany, receive
from .models import BackupJob, BackupResult, BackupSource
from .week import nights

log = logging.getLogger("eve.backups")

MAX_BODY = 64 * 1024
HISTORY = 30


def _answer(status):
    """Trả lời ngắn, không ghi địa chỉ vào nhật ký vì trong đó có mã bí mật."""
    response = HttpResponse(status=status)
    response._has_been_logged = True
    return response


@csrf_exempt
@login_not_required
@never_cache
def inbox(request, token):
    """NAS gửi kết quả backup về đây. Sai mã hay sai IP đều trả lời giống nhau."""
    if request.method != "POST":
        return _answer(405)
    body = request.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        return _answer(413)
    try:
        receive(token, client_ip(request), body)
    except Refused:
        return _answer(404)
    except TooMany:
        return _answer(429)
    except Exception:
        # Để Django tự báo lỗi thì địa chỉ kèm mã bí mật nằm trong nhật ký.
        log.exception("Chưa ghi được tin NAS gửi tới")
        return _answer(500)
    return _answer(204)


@never_cache
@require_safe
def backup_list(request):
    now = timezone.now()
    jobs = list(BackupJob.objects.select_related("source__device"))
    nights(jobs, timezone.localdate(now))
    for job in jobs:
        job.late = job.is_watched and job.is_late(now)
    sources = list(BackupSource.objects.select_related("device"))
    # Một truy vấn cho mọi nguồn, mỗi nguồn giữ ba tin chưa đọc được đầu tiên.
    unread = {}
    for row in BackupResult.objects.filter(state=BackupResult.State.UNREAD):
        kept = unread.setdefault(row.source_id, [])
        if len(kept) < 3:
            kept.append(row)
    for source in sources:
        source.unread = unread.get(source.pk, [])
    bad = [job for job in jobs if job.is_watched and (job.late or not job.is_ok)]
    context = {
        "stats": _stats(jobs, bad),
        "jobs": sorted(jobs, key=lambda job: (not job.is_watched, job.is_ok and not job.late)),
        "bad": bad,
        "sources": sources,
    }
    return render(request, "backups/backup_list.html", context)


def _stats(jobs, bad):
    watched = [job for job in jobs if job.is_watched]
    nightly = [night["row"] for job in watched for night in job.nights if night["row"]]
    good = sum(row.state == BackupJob.State.OK for row in nightly)
    late = sum(job.late for job in watched)
    failed = len(bad) - late
    return [
        stat(
            "backupsrv",
            "Job đạt",
            len(watched) - len(bad),
            "lần chạy gần nhất",
            unit=f"/ {len(watched)}",
            level="warning" if bad else "ok",
        ),
        stat(
            "bad",
            "Job lỗi",
            failed,
            "xem ghi chú bên dưới" if failed else "không có",
            "danger" if failed else "ok",
        ),
        stat(
            "clock",
            "Quá giờ",
            late,
            "không thấy kết quả" if late else "đúng giờ cả",
            "warning" if late else "ok",
        ),
        stat(
            "history",
            "Đạt trong 7 ngày",
            f"{good * 100 // len(nightly)}%" if nightly else "Chưa có",
            f"{good} trên {len(nightly)} lần chạy",
        ),
    ]


def _show_address(request, source, token):
    """Địa chỉ đầy đủ chỉ hiện một lần này, sau đó chỉ tạo được địa chỉ mới."""
    path = reverse("nhan-backup", args=[token])
    context = {"source": source, "address": f"https://{settings.EVE_HOST}{path}"}
    return render(request, "backups/source_address.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def source_edit(request, pk=None):
    source = get_object_or_404(BackupSource.objects.select_related("device"), pk=pk) if pk else None
    form = SourceForm(request.POST or None, instance=source)
    if request.method == "POST" and form.is_valid():
        if source:
            form.save()
            messages.success(request, f"Đã lưu {source}")
            return redirect("backup")
        token = form.instance.new_token()
        return _show_address(request, form.save(), token)
    return render(request, "backups/source_form.html", {"form": form, "source": source})


@never_cache
@require_POST
def source_renew(request, pk):
    with transaction.atomic():
        source = get_object_or_404(BackupSource.objects.select_for_update(), pk=pk)
        token = source.new_token()
        source.save()
    return _show_address(request, source, token)


@require_POST
def source_delete(request, pk):
    source = get_object_or_404(BackupSource, pk=pk)
    if request.POST.get("dong-y") != "1":
        messages.error(request, "Đánh dấu ô đồng ý trước khi xoá")
        return redirect("backup-nguon", source.pk)
    name = str(source)
    source.delete()
    messages.success(request, f"Đã xoá nguồn {name} cùng kết quả đã nhận")
    return redirect("backup")


@never_cache
@require_http_methods(["GET", "POST"])
def job_detail(request, pk):
    job = get_object_or_404(BackupJob.objects.select_related("source__device"), pk=pk)
    form = JobForm(request.POST or None, instance=job)
    if request.method == "POST" and form.is_valid():
        # Tin mới có thể tới giữa lúc này, chỉ ghi hai ô trên trang.
        form.instance.save(update_fields=form.Meta.fields)
        messages.success(request, f"Đã lưu {job}")
        return redirect("backup")
    context = {"form": form, "job": job, "results": job.results.all()[:HISTORY]}
    return render(request, "backups/job_detail.html", context)
