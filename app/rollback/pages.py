"""Trang duyệt hoàn tác, khôi phục. Container cong trả lời: mở được file cấu hình, có khoá ký."""

from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.proof import ProofForm, prove
from configs import bundle, compare, files, guides
from configs.models import ConfigCopy
from journal.models import Entry
from runs.pages import LOST, cong_page
from vault.client import SecretLost, VaultProblem

from . import approve, plan, reverse

BROKEN = "File cấu hình bị hỏng hoặc bị mất, không mở được"
NOT_READY = "Kho mật khẩu chưa sẵn sàng nên chưa mở được file cấu hình"


def _submit(request, form, what, asked, work):
    """Đúng mã MFA thì ghi yêu cầu, chuyển sang trang theo dõi. None là ở lại trang."""
    if not (form.is_valid() and prove(form, what)):
        return None
    try:
        with transaction.atomic():
            request.access.spend(*asked)
            return redirect(work())
    except SecretLost:
        form.add_error(None, LOST)
    except (VaultProblem, approve.Unready) as problem:
        form.add_error(None, str(problem))
    except files.FileBroken:
        form.add_error(None, BROKEN)
    return None


def _reverse(entry):
    """Lệnh ngược để xem, đã che bí mật."""
    before, after = entry.before, entry.after
    if before is None or after is None or not (before.is_text and after.is_text):
        return {}
    try:
        texts = approve.text_of(before), approve.text_of(after)
    except files.FileBroken:
        return {"problem": BROKEN}
    except (SecretLost, VaultProblem):
        return {"problem": NOT_READY}
    if compare.is_too_big(*texts):
        return {"problem": "File quá lớn nên không soạn lệnh ngược, dùng Khôi phục"}
    found = reverse.build(before.platform, *texts)
    if found is None:
        return {}
    lines = compare.masked_lines(found.text) if found.commands else []
    return {"commands": "\n".join(lines), "notes": found.notes}


@cong_page
def undo(request, pk):
    rows = Entry.objects.select_related("device", "before", "after")
    entry = get_object_or_404(rows, pk=pk)
    asked = "kp", request.path, f"Hoàn tác thay đổi của {entry.device}", entry.device.site_id
    request.access.risky(*asked)
    refusal, form = plan.undo_refusal(entry), ProofForm(request, request.user)
    if not refusal and (
        done := _submit(
            request,
            form,
            "duyệt hoàn tác",
            asked,
            lambda: approve.submit_undo(entry, request.user, request.session.session_key),
        )
    ):
        return done
    is_steps = entry.after and entry.after.platform == approve.Platform.MIKROTIK
    context = {"entry": entry, "refusal": refusal, "form": form, "is_steps": is_steps}
    return render(request, "rollback/undo.html", context | _reverse(entry))


@cong_page
def restore(request, pk):
    rows = ConfigCopy.objects.select_related("device", "restore")
    copy = get_object_or_404(rows, pk=pk)
    text = f"Khôi phục {copy.device} về bản {timezone.localtime(copy.taken_at):%H:%M %d/%m/%Y}"
    asked = "kp", request.path, text, copy.device.site_id
    request.access.risky(*asked)
    refusal, form = plan.restore_refusal(copy), ProofForm(request, request.user)
    if not refusal and (
        done := _submit(
            request,
            form,
            "duyệt khôi phục",
            asked,
            lambda: approve.submit_restore(copy, request.user, request.session.session_key),
        )
    ):
        return done
    text_name, file_name = bundle.names(copy)
    context = {
        "copy": copy,
        "device": copy.device,
        "refusal": refusal,
        "form": form,
        "steps": guides.steps(copy.platform, text_name, file_name),
        "is_mikrotik": copy.platform == approve.Platform.MIKROTIK,
        "has_file": bool(file_name),
    }
    return render(request, "rollback/restore.html", context)
