from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from audit.log import record
from audit.models import AuditEvent
from core.params import choice_param, id_param, query_without_page
from inventory.models import Device
from monitor.pages import data_page
from playbooks import content as contents
from playbooks.models import Playbook
from playbooks.rules import Level, Platform

from . import brake, grants, plan
from .forms import ScheduleForm
from .models import Event, Grant, Proof, Run, Schedule, Target
from .pages import undo_refusal

PER_PAGE = 30
# Bộ chạy lệnh nhận yêu cầu mỗi giây, lâu hơn mức này là nó đang dừng.
SLOW = timedelta(seconds=15)
LINES = Event.Kind


def _progress(run):
    """Từng thiết bị, từng bước, kèm việc đã làm."""
    targets = list(
        run.targets.select_related("device__site", "before", "after").prefetch_related("events")
    )
    for target in targets:
        target.steps = [line | {"state": "", "text": ""} for line in target.lines]
        target.notes, target.undone = [], []
        for event in target.events.all():
            if event.step is None:
                target.notes.append(event)
            elif event.is_undo:
                if event.kind == LINES.SENT:
                    target.undone.append({"command": event.command, "at": event.at, "state": ""})
                elif event.kind != LINES.NOTE:
                    target.undone[-1] |= {"state": event.kind, "text": event.text}
            else:
                step = target.steps[event.step]
                if event.kind == LINES.SENT:
                    step |= {"state": "sent", "at": event.at}
                else:
                    step |= {"state": event.kind, "text": event.text}
        target.can_undo = not run.is_live and run.is_change and not undo_refusal(target)
        # Nhãn ở lịch sử giữ nguyên, trang chi tiết nói thêm là máy đã tự về.
        target.is_back = any(event.kind == LINES.BACK for event in target.events.all())
        target.left_lines = plan.undo_lines(target) if target.state == Target.State.LEFT else []
    done = sum(1 for target in targets if target.ended_at)
    return {
        "run": run,
        "targets": targets,
        "position": min(done + 1, len(targets)),
        "is_slow": run.state == Run.State.WAITING and timezone.now() - run.asked_at > SLOW,
    }


RELATED = ("version__playbook", "user", "grant", "change", "schedule", "undo_of__run")


@data_page
def run_view(request, pk):
    run = get_object_or_404(Run.objects.select_related(*RELATED), pk=pk)
    return render(request, "runs/detail.html", _progress(run))


@data_page
def run_live(request, pk):
    """Trang đang mở gọi lại mỗi 2 giây. Xong thì bảo trình duyệt tải lại cả trang."""
    run = get_object_or_404(Run.objects.select_related(*RELATED), pk=pk)
    response = render(request, "runs/live.html", _progress(run))
    if not run.is_live:
        response["HX-Refresh"] = "true"
    return response


@data_page
def history(request):
    rows = Run.objects.select_related("version", "user", "schedule").prefetch_related(
        "targets__device"
    )
    state = choice_param(request, "ket-qua", Run.State.values)
    device = Device.objects.filter(pk=id_param(request, "thiet-bi")).first()
    if state:
        rows = rows.filter(state=state)
    if device:
        rows = rows.filter(targets__device=device)
    context = {
        "page": Paginator(rows, PER_PAGE).get_page(request.GET.get("trang")),
        "query": query_without_page(request),
        "states": Run.State.choices,
        "state": state,
        "devices": Device.objects.filter(run_targets__isnull=False).distinct().order_by("name"),
        "device": device,
    }
    return render(request, "runs/history.html", context)


@require_POST
def emergency_stop(request):
    brake.pull(request.user)
    messages.warning(
        request,
        "Đã dừng khẩn cấp. Trong 5 giây không còn lệnh mới, mọi quyền đã thu hồi, lịch chạy đang "
        "tạm ngưng.",
    )
    run = Run.objects.live().first()
    return redirect(run or "chay-lenh")


@require_POST
def release(request):
    brake.release(request.user)
    messages.success(request, "Đã bật lại lịch chạy")
    return redirect("chay-lenh")


@require_POST
def grant_end(request, pk):
    grant = get_object_or_404(Grant, pk=pk)
    if grants.end(Grant.objects.filter(pk=pk), "Bấm kết thúc"):
        record(AuditEvent.Action.RUN, f"Kết thúc quyền {grant}", obj=grant)
        messages.success(request, "Đã thu hồi quyền")
    return redirect("chay-lenh")


@data_page
def platforms(request):
    proofs = list(Proof.objects.select_related("user"))
    rows = [
        {
            "platform": platform,
            "refusal": plan.change_refusal(platform),
            "tested": plan.TESTED.get(platform, ""),
            "proofs": [proof for proof in proofs if proof.platform == platform],
        }
        for platform in Platform
    ]
    return render(request, "runs/platforms.html", {"rows": rows})


@data_page
def schedules(request):
    rows = list(Schedule.objects.select_related("playbook").prefetch_related("devices"))
    # Lần chạy gần nhất của mọi lịch trong một truy vấn.
    newest = Run.objects.filter(schedule__in=rows).order_by("schedule_id", "-asked_at")
    last = {run.schedule_id: run for run in newest.distinct("schedule_id")}
    for row in rows:
        row.last = last.get(row.pk)
    return render(request, "runs/schedules.html", {"rows": rows})


@never_cache
@require_http_methods(["GET", "POST"])
def schedule_edit(request, playbook_pk=None, pk=None):
    schedule = get_object_or_404(Schedule, pk=pk) if pk else Schedule()
    playbook = schedule.playbook if pk else get_object_or_404(Playbook, pk=playbook_pk)
    schedule.playbook, version = playbook, playbook.latest
    problem = version.refusal()
    if version.level != Level.READ:
        problem = "Chỉ đặt lịch được cho kịch bản chỉ đọc"
    if problem:
        messages.error(request, f"Chưa đặt lịch được: {problem[0].lower()}{problem[1:]}")
        return redirect(playbook)
    choices = plan.choices(contents.platforms(version.content), Level.READ, by_schedule=True)
    data = request.POST if request.method == "POST" else None
    form = ScheduleForm(version.content, choices, schedule, data)
    if form.is_bound and form.is_valid():
        row = form.save()
        messages.success(request, f"Đã lưu lịch {row.when}")
        return redirect("lich-chay")
    left_out = [choice for choice in choices if choice.refusal]
    context = {"form": form, "schedule": schedule, "playbook": playbook, "left_out": left_out}
    return render(request, "runs/schedule_form.html", context)


@require_POST
def schedule_toggle(request, pk):
    row = get_object_or_404(Schedule, pk=pk)
    row.is_on = request.POST.get("bat") == "1"
    row.next_at = row.after(timezone.now())
    row.save()
    messages.success(request, "Đã bật lịch" if row.is_on else "Đã tắt lịch")
    return redirect("lich-chay")


@require_POST
def schedule_remove(request, pk):
    """Lần chạy cũ vẫn giữ, chỉ không còn trỏ tới lịch này."""
    get_object_or_404(Schedule, pk=pk).delete()
    messages.success(request, "Đã xoá lịch")
    return redirect("lich-chay")
