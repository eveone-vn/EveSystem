"""Các trang nhận mật khẩu AD. Container cong trả lời, chỉ nơi này cất được vào ngăn tạm."""

from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from connect.sessions import super_admin_only
from inventory.models import Device
from vault.client import SecretLost, VaultProblem

from . import ask
from .forms import CheckForm, ControllerForm
from .models import Check, Controller


def _page(view):
    view = super_admin_only(require_http_methods(["GET", "POST"])(view))
    hidden = ("read_password", "unlock_password", "password")
    return never_cache(sensitive_post_parameters(*hidden)(view))


def _send(request, form, device, kind, settings, passwords):
    """True là đã giao việc, lỗi thì ghi vào form."""
    if device.ad_checks.filter(state__in=Check.LIVE).exists():
        form.add_error(None, "Lần trước còn đang chạy, đợi xong rồi thử lại")
        return False
    try:
        ask.send(request.user, device, kind, settings, passwords)
    except (SecretLost, VaultProblem):
        form.add_error(None, "Kho mật khẩu chưa sẵn sàng, thử lại sau")
        return False
    return True


def _as_last_sent(device, controller):
    """Lần thử trước không đạt thì điền lại những gì đã nhập, trừ mật khẩu."""
    last = device.ad_checks.filter(kind=Check.Kind.PROVE).first()
    if last and last.state == Check.State.FAILED:
        kept = {name: value for name, value in last.settings.items() if name != "address"}
        return Controller(device=device, **kept)
    return controller or Controller(device=device)


@_page
def controller_edit(request, device_pk):
    device = get_object_or_404(Device, pk=device_pk, is_active=True)
    controller = Controller.objects.filter(device=device).first()
    form = ControllerForm(_as_last_sent(device, controller), request.POST or None)
    if form.is_valid():
        if not device.mgmt_ip:
            form.add_error(None, "Ghi IP quản trị ở hồ sơ thiết bị trước")
        elif _send(request, form, device, Check.Kind.PROVE, form.settings, form.passwords):
            return redirect("ad", device.pk)
    context = {"form": form, "device": device, "controller": controller}
    return render(request, "directory/edit.html", context)


@_page
def check_new(request, device_pk):
    controller = get_object_or_404(
        Controller.objects.select_related("device"), pk=device_pk, device__is_active=True
    )
    form = CheckForm(controller, request.POST or None)
    if form.is_valid():
        names = ("port", "mark", "read_point", "read_user")
        settings = {name: getattr(controller, name) for name in names}
        settings["idle_days"] = form.cleaned_data["idle_days"]
        passwords = {"read": form.cleaned_data["password"]}
        if _send(request, form, controller.device, Check.Kind.READ, settings, passwords):
            return redirect("ad", controller.pk)
    context = {"form": form, "controller": controller, "device": controller.device}
    return render(request, "directory/check.html", context)
