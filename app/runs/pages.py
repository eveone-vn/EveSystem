"""Các trang cấp quyền, duyệt chạy. Container cong trả lời, vì chỉ nơi này ký được."""

from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from accounts.proof import ProofForm, prove
from audit.log import record
from audit.models import AuditEvent
from changes import steps
from changes.models import Change
from core.params import id_param, text_param
from directory import ask as shelf
from directory.forms import PasswordForm
from playbooks import content as contents
from playbooks.models import Playbook
from playbooks.rules import Level, Platform, Refused
from playbooks.views import filled_by_ai
from vault.client import SecretLost, VaultProblem

from . import approve, grants, plan, seal
from .forms import (
    ChangeForm,
    GrantForm,
    MinutesForm,
    ProofRecordForm,
    RunForm,
    check_lines,
    digest_of,
)
from .models import Grant, Run, Target

LOST = "Một tài khoản không còn mật khẩu trong kho, nhập lại ở trang thiết bị"
UNDO_MINUTES = 15


def cong_page(view):
    view = require_http_methods(["GET", "POST"])(view)
    return never_cache(sensitive_post_parameters("code", "passkey", "ad_password")(view))


def _grant_note(grant):
    text = f"Cấp quyền {grant} tới {timezone.localtime(grant.expires_at):%H:%M %d/%m}"
    record(AuditEvent.Action.RUN, text, obj=grant)


def _saved_first(shown):
    if all(row["choice"].platform == Platform.AD for row in shown):
        return "Không sao lưu, mở khoá người dùng không đổi cấu hình nào"
    return "EveSystem tự sao lưu ngay trước khi chạy, sao lưu lỗi thì không chạy"


def _change_for(version, shown, form, user, minutes):
    """Phiếu ở bước Thực hiện cho lần chạy này. Có thể raise steps.NotReady."""
    data = form.cleaned_data
    if change := data["change"]:
        return change if change.started_at else steps.move(change.pk, "bat-dau", user)
    now = timezone.now()
    undo = [line["undo"] or f"Không: {line['no_undo']}" for row in shown for line in row["lines"]]
    change = Change.objects.create(
        title=f"{version.content['name']}, chạy từ kịch bản"[:200],
        reason=data["reason"],
        impact=data["impact"],
        plan_start=now,
        plan_end=now + timedelta(minutes=minutes),
        requester=user,
        approver=user,
        performer=user,
        backup_note=_saved_first(shown),
        rollback="\n".join(dict.fromkeys(text for text in undo if text != "Không: "))[:4000],
        notified=data["notified"],
        way_in=data["way_in"],
    )
    change.devices.set([row["choice"].device for row in shown])
    steps.move(change.pk, "duyet", user)
    return steps.move(change.pk, "bat-dau", user)


class RunPage:
    """Chọn thiết bị, nhập giá trị, xem đúng lệnh, duyệt. Tất cả trên một trang."""

    def __init__(self, request, version):
        self.request, self.version = request, version
        self.is_change = version.level == Level.CHANGE
        self.is_go = request.method == "POST" and "chay" in request.POST
        self.ai = filled_by_ai(request, version.playbook_id)
        values = self.ai["values"] if self.ai else {}
        self.choices = plan.choices(contents.platforms(version.content), version.level)
        self.form = RunForm(
            version.content,
            self.choices,
            request.POST if request.method == "POST" else None,
            initial=self._from_link() | {f"o-{key}": value for key, value in values.items()},
        )
        self.shown, self.grant, self.minutes, self.proof, self.change = None, None, None, None, None
        self.password, self.ad_part = None, "unlock" if self.is_change else "read"
        if self.form.is_bound and self.form.is_valid():
            try:
                self.shown = check_lines(version, self.form.picked, self.form.values)
            except Refused as problem:
                self.form.add_error(None, problem.message)
        if self.shown:
            self._ask_the_rest()

    def _from_link(self):
        """Điền sẵn khi mở từ một cảnh báo. Vẫn phải xem lệnh rồi duyệt như tự nhập."""
        names = [f"o-{field['key']}" for field in self.version.content["inputs"]]
        sent = {name: text_param(self.request, name) for name in names}
        device = id_param(self.request, "thiet-bi")
        return {name: text for name, text in sent.items() if text} | (
            {"devices": [device]} if device else {}
        )

    def _ask_the_rest(self):
        devices = [row["choice"].device for row in self.shown]
        sent = self.request.POST if self.is_go else None
        login = self.request.session.session_key
        self.grant = grants.cover(login, devices, self.version.level)
        if self.grant is None:
            self.minutes = MinutesForm(sent)
            self.proof = ProofForm(self.request, self.request.user, is_sent=self.is_go)
        if self.is_change:
            self.change = ChangeForm(devices, sent)
        controllers = [
            row["choice"].device.controller
            for row in self.shown
            if row["choice"].platform == Platform.AD
        ]
        if controllers:
            names = {getattr(row, f"{self.ad_part}_user") for row in controllers}
            self.password = PasswordForm(names, sent)

    @property
    def checks(self):
        """Những điều đã kiểm tra, hiện cạnh nút duyệt."""
        version, count = self.version, max(plan.changes(row["lines"]) for row in self.shown)
        approved = timezone.localtime(version.approved_at)
        found = [
            f"Bản {version.number}, duyệt ngày {approved:%d/%m/%Y}, chưa ai sửa",
            "Mọi lệnh nằm trong danh sách cho phép",
            "Giá trị đã nhập đúng dạng, không đổi nghĩa của lệnh",
        ]
        if self.is_change:
            names = {Platform(row["choice"].platform).label for row in self.shown}
            found += [
                f"{', '.join(sorted(names))} đã thử đạt, được chạy lệnh thay đổi",
                f"{count} thay đổi mỗi thiết bị, giới hạn là {contents.MAX_CHANGES}",
                _saved_first(self.shown),
            ]
        return found

    def go(self):
        """Đã bấm duyệt. Trả về lần chạy, hoặc None kèm lỗi trong các form."""
        if not self.is_go or not self.shown:
            return None
        if self.request.POST.get("ma-bam") != digest_of(self.shown):
            self.form.add_error(None, "Lệnh khác với bản anh vừa xem. Xem lại rồi duyệt")
            return None
        forms = [form for form in (self.change, self.password, self.minutes, self.proof) if form]
        # Xem hết để mọi ô sai hiện cùng lúc.
        if not all([form.is_valid() for form in forms]):
            return None
        if self.is_change:
            self.request.access.risky(*self._asked)
        if self.proof and not prove(self.proof, "duyệt chạy lệnh"):
            return None
        try:
            with transaction.atomic():
                return self._submit()
        except steps.NotReady as problem:
            self.change.add_error("change", str(problem))
        except SecretLost:
            self.form.add_error(None, LOST)
        except VaultProblem as problem:
            self.form.add_error(None, str(problem))
        return None

    @property
    def _asked(self):
        """Lời duyệt chỉ dùng cho đúng các lệnh, đúng các thiết bị đang hiện trên trang."""
        devices = [row["choice"].device for row in self.shown]
        names = ", ".join(str(device) for device in devices)
        target = f"{self.request.path}?ma={digest_of(self.shown)[:16]}"
        what = f"Chạy {self.version.content['name']} trên {names}"
        return "cl", target, what, *(device.site_id for device in devices)

    def _submit(self):
        user, version = self.request.user, self.version
        minutes = self.minutes.cleaned_data["minutes"] if self.minutes else 30
        change = None
        if self.is_change:
            self.request.access.spend(*self._asked)
            change = _change_for(version, self.shown, self.change, user, minutes)
        if (grant := self.grant) is None:
            devices = [row["choice"].device for row in self.shown]
            grant = grants.give(
                user, self.request.session.session_key, devices, version.level, minutes
            )
            _grant_note(grant)
        picked = [row["choice"] for row in self.shown]
        run = approve.submit(
            version, self.form.values, picked, grant, change=change, from_ai=bool(self.ai)
        )
        if self.password:
            passwords = {self.ad_part: self.password.cleaned_data["ad_password"]}
            Run.objects.filter(pk=run.pk).update(token=shelf.put_away(passwords, run.pk))
        return run


@cong_page
def run_new(request, pk):
    playbook = get_object_or_404(Playbook, pk=pk)
    version = playbook.versions.select_related("playbook").get(number=playbook.number)
    if problem := version.refusal():
        messages.error(request, f"Chưa chạy được: {problem.lower()}")
        return redirect(playbook)
    page = RunPage(request, version)
    if run := page.go():
        return redirect(run)
    context = {
        "page": page,
        "playbook": playbook,
        "version": version,
        "form": page.form,
        "left_out": [choice for choice in page.choices if choice.refusal],
        "digest": digest_of(page.shown) if page.shown else "",
        "total": sum(plan.changes(row["lines"]) for row in page.shown or []),
    }
    return render(request, "runs/new.html", context)


@cong_page
def grant_new(request):
    choices = plan.choices(set(plan.PLATFORMS.values()), Level.READ)
    form = GrantForm(choices, request.POST if request.method == "POST" else None)
    form.guard = request.access
    proof = ProofForm(request, request.user)
    if form.is_bound and all([form.is_valid(), proof.is_valid()]) and prove(proof, "cấp quyền"):
        data = form.cleaned_data
        devices = [choice.device for choice in form.picked]
        login = request.session.session_key
        try:
            grant = grants.give(request.user, login, devices, data["level"], data["minutes"])
        except SecretLost:
            form.add_error(None, LOST)
        except VaultProblem as problem:
            form.add_error(None, str(problem))
        else:
            _grant_note(grant)
            until = f"{timezone.localtime(grant.expires_at):%H:%M %d/%m}"
            messages.success(request, f"Đã cấp quyền trên {len(devices)} thiết bị tới {until}")
            return redirect("chay-lenh")
    left_out = [choice for choice in choices if choice.refusal]
    context = {"form": form, "proof": proof, "left_out": left_out, "long": Grant.LONG}
    return render(request, "runs/grant.html", context)


def undo_refusal(target):
    """Vì sao chưa hoàn tác được thiết bị này. Chuỗi rỗng là được."""
    if target.ended_at is None or target.state not in (Target.State.DONE, Target.State.LEFT):
        return "Thiết bị này không có gì để hoàn tác"
    if target.undone_by.filter(state__in=("waiting", "running", "done")).exists():
        return "Đã hoàn tác rồi hoặc đang hoàn tác"
    if not plan.undo_lines(target):
        return "Lần chạy này không có lệnh hoàn tác"
    (choice,) = plan.choices([target.platform], Level.CHANGE, only=[target.device_id]) or [None]
    return choice.refusal if choice else "Thiết bị không còn đúng loại như lúc chạy"


@cong_page
def run_undo(request, pk):
    targets = Target.objects.select_related("device", "run__version__playbook")
    target = get_object_or_404(targets, pk=pk)
    if problem := undo_refusal(target):
        messages.error(request, problem)
        return redirect(target.run)
    asked = "cl", request.path, f"Hoàn tác {target}", target.device.site_id
    request.access.risky(*asked)
    form = ProofForm(request, request.user)
    if form.is_valid() and prove(form, "duyệt hoàn tác"):
        login = request.session.session_key
        try:
            with transaction.atomic():
                request.access.spend(*asked)
                grant = grants.give(
                    request.user, login, [target.device], Level.CHANGE, UNDO_MINUTES
                )
                _grant_note(grant)
                return redirect(approve.submit_undo(target, grant))
        except SecretLost:
            form.add_error(None, LOST)
        except VaultProblem as problem:
            form.add_error(None, str(problem))
    context = {"target": target, "lines": plan.undo_lines(target), "form": form}
    return render(request, "runs/undo.html", context)


@cong_page
def proof_new(request):
    initial = {"platform": request.GET.get("hang"), "tested_on": timezone.localdate()}
    form = ProofRecordForm(request.POST or None, initial=initial)
    code = ProofForm(request, request.user)
    if form.is_bound and all([form.is_valid(), code.is_valid()]) and prove(code, "ghi hồ sơ thử"):
        row = form.save(commit=False)
        row.user, row.is_good = request.user, form.cleaned_data["is_good"]
        try:
            row.signature = seal.sign("ho-so", row.facts)
        except (SecretLost, VaultProblem):
            form.add_error(None, "Kho mật khẩu chưa có khoá ký, thử lại sau")
        else:
            row.save()
            word = "mở" if row.is_good else "khoá"
            text = f"Ghi hồ sơ thử {row}: {word} phần thay đổi"
            record(AuditEvent.Action.UPDATE, text, obj=row)
            messages.success(request, f"Đã {word} phần thay đổi của {row.get_platform_display()}")
            return redirect(reverse("hang"))
    return render(request, "runs/proof.html", {"form": form, "code": code})
