from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods, require_POST

from accounts.confirm import is_confirmed
from accounts.seal import SealBroken
from audit.log import record
from audit.models import AuditEvent
from inventory.models import Device
from monitor.models import SnmpAccount
from vault.client import SecretLost, VaultProblem, vault
from vault.signals import secret_revealed

from .forms import DeviceAccountForm, RevealForm
from .models import DeviceAccount

VAULT_DOWN = "Kho mật khẩu chưa sẵn sàng nên chưa lưu gì. Thử lại sau một phút."


@never_cache
@sensitive_post_parameters("password", "key", "enable")
@require_http_methods(["GET", "POST"])
def account_edit(request, device_pk, pk=None):
    """Chỉ Super Admin: tài khoản này quyết định EveSystem vào thiết bị bằng quyền gì."""
    device = get_object_or_404(Device, pk=device_pk, is_active=True)
    account = get_object_or_404(DeviceAccount, pk=pk, device=device) if pk else None
    title = account.username if account else ""
    form = DeviceAccountForm(request.POST or None, instance=account or DeviceAccount(device=device))
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("purpose", "Thiết bị này đã có tài khoản loại đó")
        except VaultProblem:
            form.add_error(None, VAULT_DOWN)
        else:
            messages.success(request, f"Đã lưu tài khoản {saved}")
            return redirect(device)
    context = {"form": form, "device": device, "account": account, "title": title}
    return render(request, "connect/account_form.html", context)


@require_POST
def account_delete(request, device_pk, pk):
    account = get_object_or_404(DeviceAccount, pk=pk, device=device_pk)
    device, name, paths = account.device, str(account), [account.path(n) for n in account.names]
    try:
        with transaction.atomic():
            account.delete()
            for path in paths:
                vault().drop(path)
    except VaultProblem:
        messages.error(request, "Kho mật khẩu chưa sẵn sàng nên chưa xoá. Thử lại sau một phút.")
    else:
        messages.success(request, f"Đã xoá tài khoản {name} khỏi EveSystem")
    return redirect(device)


@sensitive_variables("secrets")
def _reveal(request, target, *, what, rows, back, edit, sites):
    """rows: hàm trả về các cặp nhãn, giá trị, chỉ gọi khi đã xác minh xong."""
    asked = "mk", request.path, f"Xem {what}", *sites
    request.access.risky(*asked)
    form, secrets, lost = RevealForm(request, request.user), [], target.is_lost
    if not lost and request.method == "POST" and is_confirmed(form, f"xem {what}"):
        reason = form.cleaned_data["reason"]
        try:
            # Kho chưa mở được thì lời duyệt vẫn còn.
            with transaction.atomic():
                request.access.spend(*asked)
                secrets = rows()
        except VaultProblem as problem:
            form.add_error(None, f"{problem}. Thử lại sau một phút.")
        except (SecretLost, SealBroken):
            type(target).objects.filter(pk=target.pk).update(is_lost=True)
            lost = True
        else:
            # Ghi trước khi hiện: không ghi được nhật ký thì cũng không hiện mật khẩu.
            record(AuditEvent.Action.REVEAL, f"Xem {what}, lý do: {reason}", obj=target)
            secret_revealed.send(sender=type(target), what=what, reason=reason)
    context = {
        "what": what,
        "form": form,
        "secrets": secrets,
        "lost": lost,
        "back": back,
        "edit": edit,
    }
    return render(request, "connect/reveal.html", context)


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def device_reveal(request, pk):
    account = get_object_or_404(DeviceAccount.objects.select_related("device"), pk=pk)
    if not account.names:
        return redirect(account.device)

    def rows():
        found = [(account.LABELS[name], account.secret(name)) for name in account.names]
        return [("Tên đăng nhập", account.username), *found]

    return _reveal(
        request,
        account,
        what=f"mật khẩu {account}",
        rows=rows,
        back=account.device.get_absolute_url(),
        edit=account.get_absolute_url(),
        sites=[account.device.site_id],
    )


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def snmp_reveal(request, pk):
    account = get_object_or_404(SnmpAccount, pk=pk)

    def rows():
        found = [(account.LABELS[name], account.secret(name)) for name in account.names]
        return [("Tên người dùng", account.username), *found] if account.is_v3 else found

    return _reveal(
        request,
        account,
        what=f"bộ mật khẩu SNMP {account}",
        rows=rows,
        back=reverse("snmp"),
        edit=account.get_absolute_url(),
        sites=[],
    )
