from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.forms import CodeForm
from accounts.views import confirm_code
from assistant.models import Ask, Job, State
from audit.log import record
from audit.models import AuditEvent
from chat.models import Step
from core.params import choice_param, id_param

from . import content as contents
from .examples import EXAMPLES
from .forms import NEW_INPUT, NEW_STEP, PlaybookForm, ValuesForm
from .inputs import InputType
from .models import Playbook, PlaybookVersion
from .rules import Level, Platform, Refused

FILTERS = [
    ("doc", "Chỉ đọc"),
    ("thay-doi", "Có thay đổi"),
    ("cho-duyet", "Chờ duyệt"),
    ("ngung", "Đã ngừng dùng"),
]


def _matches(playbook, picked):
    if picked == "ngung":
        return not playbook.is_active
    if not playbook.is_active:
        return False
    version = playbook.shown
    return {
        "": True,
        "doc": version.level == Level.READ,
        "thay-doi": version.level == Level.CHANGE,
        "cho-duyet": not version.approved_at,
    }[picked]


@never_cache
@require_safe
def playbook_list(request):
    picked = choice_param(request, "loai", [slug for slug, _ in FILTERS])
    latest = {}
    for version in PlaybookVersion.objects.order_by("number"):
        latest[version.playbook_id] = version
    playbooks = list(Playbook.objects.order_by("-is_active", "name"))
    for playbook in playbooks:
        playbook.shown = latest[playbook.pk]
        playbook.used_for = ", ".join(p.label for p in contents.platforms(playbook.shown.content))
    context = {
        "playbooks": [playbook for playbook in playbooks if _matches(playbook, picked)],
        "total": len(playbooks),
        "filters": FILTERS,
        "picked": picked,
    }
    return render(request, "playbooks/list.html", context)


def _steps(version, approved=None):
    """Các bước để hiện. approved: bản đã duyệt trước đó, dùng để đánh dấu bước mới, bước đã sửa."""
    known = approved.content["steps"] if approved else []
    names = {key: name for key, name in contents.EXPECT}
    steps = []
    for step in version.content["steps"]:
        try:
            level = Level(contents.step_level(version.content, step)[0])
            refused = ""
        except Refused as problem:
            level, refused = None, problem.message
        steps.append(
            step
            | {
                "platform_name": Platform(step["platform"]).label,
                "expect_name": names[step["expect"]],
                "level": level,
                "refused": refused,
                "is_new": approved is not None and step not in known,
            }
        )
    return steps


def _inputs(version):
    return [
        field | {"type_name": InputType(field["type"]).label} for field in version.content["inputs"]
    ]


def _show(request, playbook, version, form=None, lines=None, from_ai=None):
    context = {
        "playbook": playbook,
        "version": version,
        "versions": playbook.versions.select_related("author", "approved_by").defer("content"),
        "steps": _steps(version),
        "inputs": _inputs(version),
        "platforms": [p.label for p in contents.platforms(version.content)],
        "refusal": version.refusal(),
        "form": form or ValuesForm(version.content, contents.platforms(version.content)),
        "from_ai": from_ai,
        "lines": lines,
    }
    return render(request, "playbooks/detail.html", context)


def _asked(request, job):
    """Câu AI đã trả lời, khi mở trang từ một gợi ý. AI chỉ điền sẵn, kiểm tra vẫn như cũ."""
    if not (pk := id_param(request, "tu-ai")):
        return None
    return Ask.objects.filter(pk=pk, job=job, state=State.DONE).first()


def _filled(request, playbook):
    """Giá trị AI điền sẵn cho đúng kịch bản này, từ một gợi ý hoặc từ trò chuyện."""
    if ask := _asked(request, Job.SUGGEST):
        found, url = ask.result, ask.get_absolute_url()
    elif pk := id_param(request, "tu-chat"):
        mine = Step.objects.filter(turn__chat__user=request.user, state=Step.State.DONE)
        step = mine.select_related("turn__chat").filter(pk=pk, name="dien_san_kich_ban").first()
        if step is None:
            return None
        found, url = step.result, f"{step.turn.chat.get_absolute_url()}#buoc-{pk}"
    else:
        return None
    return {"values": found["values"], "url": url} if found.get("playbook") == playbook else None


def _version(pk, number=None):
    playbook = get_object_or_404(Playbook, pk=pk)
    versions = PlaybookVersion.objects.select_related("author", "approved_by", "playbook")
    return playbook, get_object_or_404(
        versions, playbook=playbook, number=number or playbook.number
    )


@never_cache
@require_safe
def playbook_view(request, pk, number=None):
    playbook, version = _version(pk, number)
    form, filled = None, _filled(request, pk)
    if filled:
        form = ValuesForm(version.content, contents.platforms(version.content))
        form.initial = {f"o-{key}": value for key, value in filled["values"].items()}
    return _show(request, playbook, version, form, from_ai=filled)


@never_cache
@require_POST
def playbook_try(request, pk, number):
    """Điền giá trị để xem đúng những lệnh sẽ gửi. Chỉ hiện ra, không gửi đi đâu."""
    playbook, version = _version(pk, number)
    form = ValuesForm(version.content, contents.platforms(version.content), request.POST)
    lines = None
    if form.is_valid():
        try:
            lines = contents.build(version.content, form.cleaned_data["hang"], form.values)
        except Refused as problem:
            form.add_error(None, problem.message)
    return _show(request, playbook, version, form, lines)


@never_cache
@require_http_methods(["GET", "POST"])
def playbook_edit(request, pk=None):
    preview = None
    with transaction.atomic():
        playbook = get_object_or_404(Playbook.objects.select_for_update(), pk=pk) if pk else None
        current = playbook.number if playbook else 0
        ask = None if playbook else _asked(request, Job.DRAFT)
        content = playbook.latest.content if playbook else None
        shown = ask.result["content"] if ask else content
        initial = {"base": current}
        if shown:
            initial |= {"name": shown["name"], "summary": shown["summary"]}
        form = PlaybookForm(request.POST or None, playbook=playbook, content=shown, initial=initial)
        if request.method == "POST" and form.is_valid():
            if "kiem-tra" in request.POST:
                preview = form.level
            elif playbook and form.cleaned_data["base"] != current:
                form.data = form.data.copy()
                form.data["base"] = current
                form.add_error(
                    None,
                    f"Kịch bản này vừa được lưu bản {current} ở nơi khác. Mở kịch bản để xem. "
                    "Bấm Lưu lần nữa thì nội dung dưới đây thành bản mới, bản kia vẫn còn.",
                )
            elif content == form.content:
                messages.success(request, "Kịch bản không có gì thay đổi")
                return redirect(playbook)
            elif saved := _save(form, playbook or Playbook(), request.user):
                if ask:
                    record(
                        AuditEvent.Action.CREATE,
                        f"Kịch bản {saved} sửa từ bản nháp do AI soạn, câu hỏi {ask.pk}",
                        obj=saved.playbook,
                    )
                messages.success(request, f"Đã lưu {saved}. Bản này chờ duyệt, chưa chạy được.")
                return redirect(saved.playbook)
    context = {
        "form": form,
        "playbook": playbook,
        "name": content["name"] if content else "",
        "platforms": Platform.choices,
        "types": InputType.choices,
        "expects": contents.EXPECT,
        "new_input": NEW_INPUT,
        "new_step": NEW_STEP,
        "max_inputs": contents.MAX_INPUTS,
        "max_steps": contents.MAX_STEPS,
        "examples": [(platform.label, EXAMPLES[platform]) for platform in Platform],
        "preview": Level(preview) if preview else None,
        "from_ai": ask,
    }
    return render(request, "playbooks/form.html", context)


def _save(form, playbook, user):
    try:
        with transaction.atomic():
            return playbook.save_version(form.content, form.level, user)
    except IntegrityError:
        form.add_error("name", "Đã có kịch bản tên này")
        return None


@never_cache
@require_http_methods(["GET", "POST"])
def playbook_approve(request, pk, number):
    playbook, version = _version(pk, number)
    if version.approved_at or number != playbook.number or not playbook.is_active:
        messages.error(request, "Chỉ duyệt được bản mới nhất, đang chờ duyệt")
        return redirect(playbook)
    form = CodeForm(request.POST or None)
    if request.method == "POST" and request.POST.get("ma-bam") != version.digest:
        return HttpResponseBadRequest("Nội dung khác với bản đang xem")
    if confirm_code(request, form, "Sai mã MFA khi duyệt kịch bản"):
        problem = _approve(playbook, number, request.user)
        if problem:
            messages.error(request, problem)
        else:
            messages.success(request, f"Đã duyệt {version}")
        return redirect(playbook)
    approved = playbook.versions.exclude(approved_at=None).first()
    context = {
        "playbook": playbook,
        "version": version,
        "approved": approved,
        "steps": _steps(version, approved),
        "inputs": _inputs(version),
        "form": form,
    }
    return render(request, "playbooks/approve.html", context)


def _approve(playbook, number, user):
    """Ghi người duyệt. Trả về lý do nếu bản này không duyệt được nữa."""
    with transaction.atomic():
        locked = Playbook.objects.select_for_update().get(pk=playbook.pk)
        version = locked.versions.get(number=number)
        if locked.number != number or version.approved_at or not locked.is_active:
            return "Kịch bản vừa thay đổi ở nơi khác, xem lại rồi duyệt"
        version.approved_by, version.approved_at = user, timezone.now()
        # Kiểm tra lại toàn bộ trước khi ghi, bộ phân mức có thể đã khác lúc lưu.
        if problem := version.refusal():
            return problem
        version.save(update_fields=["approved_by", "approved_at"])
        record(
            AuditEvent.Action.UPDATE,
            f"Duyệt kịch bản {version}, {version.get_level_display().lower()}, "
            f"mã băm {version.digest[:12]}",
            obj=locked,
        )
    return ""


@require_POST
def playbook_toggle(request, pk):
    with transaction.atomic():
        playbook = get_object_or_404(Playbook.objects.select_for_update(), pk=pk)
        playbook.is_active = request.POST.get("dang-dung") == "1"
        playbook.save()
    state = "dùng trở lại" if playbook.is_active else "ngừng dùng"
    messages.success(request, f"{playbook.name} đã {state}")
    return redirect(playbook)
