from io import BytesIO
from ipaddress import ip_address
from uuid import UUID

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.confirm import ConfirmForm, is_confirmed
from audit.log import record
from audit.models import AuditEvent
from inventory.models import Device

from . import agent, trial
from .forms import AgentForm, MonitorForm, SnmpAccountForm
from .models import Monitor, SnmpAccount


def _monitor_of(pk):
    device = get_object_or_404(Device.objects.select_related("site"), pk=pk)
    found = Monitor.objects.select_related("account").filter(device=device).first()
    monitor = found or Monitor(device=device, method=Monitor.Method.SNMP3)
    monitor.device = device
    return monitor


def _uuid(text):
    try:
        return UUID(text or "")
    except ValueError:
        return None


@never_cache
@require_http_methods(["GET", "POST"])
def monitor_edit(request, pk):
    monitor = _monitor_of(pk)
    device = monitor.device
    if not device.mgmt_ip:
        messages.warning(request, f"Ghi IP quản trị của {device} trước, sau đó mới bật giám sát.")
        return redirect("thiet-bi-sua", device.pk)
    # Vừa thêm bộ mật khẩu từ trang này thì chọn sẵn bộ đó.
    added = SnmpAccount.objects.filter(pk=_uuid(request.GET.get("bo"))).first()
    form = MonitorForm(request.POST or None, instance=monitor, account=added)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            # Hai lần bấm lưu cùng lúc, lần trước đã tạo khai báo.
            messages.warning(request, "Khai báo vừa được lưu ở cửa sổ khác. Kiểm tra lại.")
            return redirect("giam-sat", device.pk)
        messages.success(request, f"Đang giám sát {device}. Số liệu đầu tiên có sau khoảng 1 phút.")
        return redirect(device)
    context = {
        "form": form,
        "device": device,
        "agent_form": AgentForm(initial={"eve_ip": _own_ip()}),
        "agent_problem": agent.problem(device),
    }
    return render(request, "monitor/monitor_form.html", context)


def _own_ip():
    """EVE_HOST là tên miền thì để người dùng tự nhập."""
    try:
        return str(ip_address(settings.EVE_HOST))
    except ValueError:
        return ""


@never_cache
@require_POST
def monitor_agent(request, pk):
    """Tải bộ cài agent. Mỗi lần tải cấp chứng chỉ mới, bộ cài cũ vẫn dùng được tới khi hết hạn."""
    device = get_object_or_404(Device, pk=pk, is_active=True)
    form = AgentForm(request.POST)
    kind = agent.KINDS.get(request.POST.get("profile"))
    if not device.mgmt_ip:
        messages.warning(request, f"Ghi IP quản trị của {device} trước, sau đó mới tải bộ cài.")
        return redirect("thiet-bi-sua", device.pk)
    if not form.is_valid():
        messages.error(request, "Nhập đúng IP của EveSystem trước khi tải bộ cài")
        return redirect("giam-sat", device.pk)
    if not kind:
        messages.error(request, "Chọn loại thiết bị Windows Server hoặc Linux")
        return redirect("giam-sat", device.pk)
    body = agent.package(device, request.POST["profile"], form.cleaned_data["eve_ip"])
    name = f"evesystem-agent-{slugify(device.name) or device.pk}.{kind.suffix}"
    return FileResponse(BytesIO(body), as_attachment=True, filename=name)


@never_cache
@require_POST
def monitor_try(request, pk):
    """Thử bằng nội dung đang chọn trên trang, chưa lưu gì."""
    monitor = _monitor_of(pk)
    form = MonitorForm(request.POST, instance=monitor)
    context = {}
    if not monitor.device.mgmt_ip:
        context["problem"] = "Thiết bị chưa có IP quản trị"
    # Chỉ xét phần liên quan tới kết nối, ô khác sai thì để lúc lưu báo.
    elif not form.is_valid() and set(form.errors) - {"is_gateway"}:
        bad_method = "method" in form.errors or "profile" in form.errors
        context["problem"] = (
            "Chọn lại loại thiết bị, cách lấy số liệu"
            if bad_method
            else "Chọn bộ mật khẩu trước khi thử"
        )
    else:
        data = form.cleaned_data
        context["result"] = trial.run(
            monitor.device,
            data["profile"],
            data["account"],
            with_agent=data["method"] == Monitor.Method.AGENT,
        )
    return render(request, "monitor/trial.html", context)


@require_POST
def monitor_toggle(request, pk):
    monitor = get_object_or_404(Monitor.objects.select_related("device"), device=pk)
    monitor.is_on = request.POST.get("giam-sat") == "1"
    monitor.save()
    state = "đang được giám sát" if monitor.is_on else "đã ngừng giám sát"
    messages.success(request, f"{monitor.device} {state}")
    return redirect(monitor.device)


@never_cache
@require_safe
def account_list(request):
    accounts = SnmpAccount.objects.annotate(used=Count("monitors"))
    return render(request, "monitor/account_list.html", {"accounts": accounts})


@never_cache
@sensitive_post_parameters("auth", "priv", "community")
@require_http_methods(["GET", "POST"])
def account_edit(request, pk=None):
    account = get_object_or_404(SnmpAccount, pk=pk) if pk else None
    name = account.name if account else ""
    # Mở từ trang khai báo giám sát thì lưu xong quay lại đúng thiết bị đó.
    number = request.GET.get("thiet-bi", "")
    device = Device.objects.filter(pk=number).first() if number.isdecimal() else None
    form = SnmpAccountForm(request.POST or None, instance=account)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("name", "Tên này đã có")
        else:
            messages.success(
                request, f"Đã lưu {saved}. Thiết bị dùng bộ này nhận mật khẩu mới sau 15 giây."
            )
            if device:
                return redirect(f"{reverse('giam-sat', args=[device.pk])}?bo={saved.pk}")
            return redirect("snmp")
    context = {"form": form, "account": account, "name": name, "device": device}
    return render(request, "monitor/account_form.html", context)


@require_POST
def account_delete(request, pk):
    account = get_object_or_404(SnmpAccount, pk=pk)
    try:
        account.delete()
        messages.success(request, f"Đã xoá {account}")
    except ProtectedError:
        messages.error(request, f"{account} đang dùng cho thiết bị nên chưa xoá được")
    return redirect("snmp")


@never_cache
@sensitive_variables("secrets")
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def account_reveal(request, pk):
    """Chỉ Super Admin, phải nhập lại mật khẩu kèm mã MFA. Trang tự ẩn mật khẩu sau 30 giây."""
    if not request.user.is_superuser:
        raise PermissionDenied
    account = get_object_or_404(SnmpAccount, pk=pk)
    form = ConfirmForm(request.POST or None)
    secrets = []
    if account.is_broken:
        form = None
    elif request.method == "POST" and is_confirmed(request, form, f"xem bộ {account}"):
        # Ghi trước khi hiện: không ghi được nhật ký thì cũng không hiện mật khẩu.
        record(AuditEvent.Action.REVEAL, f"Xem bộ mật khẩu SNMP {account}", obj=account)
        if account.is_v3:
            secrets = [
                ("Tên người dùng", account.username),
                ("Authentication password", account.secret("auth")),
                ("Privacy password", account.secret("priv")),
            ]
        else:
            secrets = [("Community", account.secret("community"))]
    context = {"account": account, "form": form, "secrets": secrets}
    return render(request, "monitor/account_reveal.html", context)
