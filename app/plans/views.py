from datetime import timedelta

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count, F
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from work.models import Task

from . import cycles
from .forms import MAX_STEP_LENGTH, MAX_STEPS, PlanForm, ProcedureForm
from .models import Plan, Procedure, ProcedureVersion
from .runner import run_plan


def _week(plans, today):
    """Số việc của 7 ngày tới: việc đang mở cộng với lần sắp tạo của kế hoạch."""
    days = [today + timedelta(days=i) for i in range(7)]
    counts = dict.fromkeys(days, 0)
    open_tasks = Task.objects.filter(closed_at=None, due_on__range=(days[0], days[-1]))
    for day in open_tasks.values_list("due_on", flat=True):
        counts[day] += 1
    for plan in plans:
        # Chu kỳ ngắn nhất là một tuần nên mỗi kế hoạch có tối đa một lần trong 7 ngày.
        if plan.is_active and not plan.is_waiting and plan.next_on in counts:
            counts[plan.next_on] += 1
    return [(cycles.WEEKDAYS[day.weekday()], day, count) for day, count in counts.items()]


@never_cache
@require_safe
def plan_list(request):
    plans = list(Plan.objects.select_related("device", "site", "procedure"))
    return render(
        request,
        "plans/plan_list.html",
        {"plans": plans, "week": _week(plans, timezone.localdate())},
    )


@never_cache
@require_http_methods(["GET", "POST"])
def plan_edit(request, pk=None):
    with transaction.atomic():
        # Khoá để không ghi đè ngày tới hạn mà bộ chạy nền vừa cập nhật.
        plan = get_object_or_404(Plan.objects.select_for_update(), pk=pk) if pk else None
        form = PlanForm(
            request.POST or None,
            instance=plan or Plan(owner=request.user, assignee=request.user),
            by=request.user,
        )
        saved = form.save() if request.method == "POST" and form.is_valid() else None
    if saved:
        # Tới hạn ngay hôm nay thì có việc luôn, không phải chờ bộ chạy nền.
        made = run_plan(saved.pk)
        messages.success(
            request, f"Đã lưu {saved.name}" + (", đã tạo việc hôm nay" if made else "")
        )
        return redirect("ke-hoach")
    name = Plan.objects.values_list("name", flat=True).get(pk=pk) if pk else ""
    return render(request, "plans/plan_form.html", {"form": form, "plan": plan, "name": name})


@require_POST
def plan_toggle(request, pk):
    with transaction.atomic():
        plan = get_object_or_404(Plan.objects.select_for_update(), pk=pk)
        plan.is_active = request.POST.get("chay") == "1"
        if plan.is_active and plan.procedure and not plan.procedure.is_active:
            messages.error(
                request,
                f"Quy trình {plan.procedure.name} đã ngừng dùng. "
                "Dùng trở lại quy trình đó, hoặc sửa kế hoạch sang quy trình khác rồi chạy lại.",
            )
            return redirect("ke-hoach")
        today = timezone.localdate()
        if plan.is_active and plan.next_on < today:
            # Thời gian tạm dừng thì không tạo bù.
            plan.move_after(today - timedelta(days=1))
        plan.save()
    if plan.is_active:
        run_plan(plan.pk)
        messages.success(request, f"{plan.name} đã chạy lại")
    else:
        messages.success(request, f"{plan.name} đã tạm dừng")
    return redirect("ke-hoach")


@never_cache
@require_safe
def procedure_list(request, pk=None):
    procedures = list(
        Procedure.objects.annotate(used=Count("versions__tasks")).order_by("-is_active", "name")
    )
    # Mỗi quy trình cần số bước của bản mới nhất, danh sách ngắn nên đọc một lần rồi ghép.
    latest = {}
    for version in ProcedureVersion.objects.select_related("author").order_by("number"):
        latest[version.procedure_id] = version
    for procedure in procedures:
        procedure.latest = latest[procedure.pk]
    chosen = None
    if pk:
        chosen = next((p for p in procedures if p.pk == pk), None) or get_object_or_404(
            Procedure, pk=pk
        )
    elif procedures:
        chosen = procedures[0]
    older = chosen.versions.select_related("author")[1:] if chosen else []
    return render(
        request,
        "plans/procedure_list.html",
        {"procedures": procedures, "chosen": chosen, "older": older, "picked": pk is not None},
    )


@never_cache
@require_http_methods(["GET", "POST"])
def procedure_edit(request, pk=None):
    procedure = get_object_or_404(Procedure, pk=pk) if pk else None
    form = ProcedureForm(request.POST or None, instance=procedure)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
                Procedure.objects.select_for_update().get(pk=saved.pk)
                before = saved.current
                if before is None or before.steps != form.steps:
                    ProcedureVersion.objects.create(
                        procedure=saved,
                        number=before.number + 1 if before else 1,
                        steps=form.steps,
                        author=request.user,
                    )
        except IntegrityError:
            form.add_error("name", "Đã có quy trình tên này")
        else:
            messages.success(request, f"Đã lưu {saved.name}, bản {saved.current.number}")
            return redirect(saved)
    name = Procedure.objects.values_list("name", flat=True).get(pk=pk) if pk else ""
    context = {
        "form": form,
        "procedure": procedure,
        "name": name,
        "new_step": {"text": "", "required": True},
        "max_steps": MAX_STEPS,
        "max_length": MAX_STEP_LENGTH,
    }
    return render(request, "plans/procedure_form.html", context)


@require_POST
def procedure_toggle(request, pk):
    procedure = get_object_or_404(Procedure, pk=pk)
    active = request.POST.get("dang-dung") == "1"
    using = procedure.plans.filter(is_active=True).order_by(F("name"))
    if not active and using:
        names = ", ".join(plan.name for plan in using[:3])
        messages.error(request, f"Còn kế hoạch đang dùng quy trình này: {names}")
        return redirect(procedure)
    procedure.is_active = active
    procedure.save()
    messages.success(request, f"{procedure.name} đã {'dùng trở lại' if active else 'ngừng dùng'}")
    return redirect(procedure)
