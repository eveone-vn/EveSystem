"""Các trang của phiên kết nối. Phần nối tới thiết bị nằm ở gateway.py."""

import secrets

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from access.catalog import FREE
from accounts.proof import is_fresh, prove, remember
from audit.log import record
from audit.models import AuditEvent
from core.middleware import CONTENT_SECURITY_POLICY
from core.net import client_ip
from core.params import id_param
from inventory.models import Device
from vault.client import SecretLost, VaultProblem
from work.models import Kind, Task

from . import gate, recording, tickets
from .forms import ConnectSettingsForm, NoteForm, OpenForm, OpenWebForm, platform_of
from .models import ConnectSettings, DeviceAccount, HostKey, Session
from .tips import tip_for

Protocol = DeviceAccount.Protocol
PER_PAGE = 25
# Bàn phím điện thoại không có các phím này.
KEYS = [
    ("Tab", "\t"),
    ("Esc", "\x1b"),
    ("Ctrl C", "\x03"),
    ("Ctrl Z", "\x1a"),
    ("↑", "\x1b[A"),
    ("↓", "\x1b[B"),
    ("?", "?"),
    ("/", "/"),
]


@never_cache
@sensitive_post_parameters("code", "passkey")
@require_http_methods(["GET", "POST"])
def session_new(request, device_pk):
    device = get_object_or_404(Device, pk=device_pk, is_active=True)
    accounts = device.accounts.exclude(protocol=Protocol.API)
    wanted = request.GET.get("bang")
    is_web = wanted == Protocol.WEB
    protocol = wanted if is_web or wanted in DeviceAccount.PORTS else Protocol.SSH
    if not is_web and accounts and not any(row.protocol == protocol for row in accounts):
        protocol = accounts[0].protocol
    name = "trang quản trị" if is_web else Protocol(protocol).label
    if not device.mgmt_ip or not (accounts or is_web):
        text = "Cần có IP quản trị, tài khoản EveSystem dùng trên thiết bị rồi mới mở được phiên."
        if is_web:
            text = "Cần có IP quản trị rồi mới mở được trang quản trị."
        messages.warning(request, text)
        return redirect(device)
    always = ConnectSettings.load().ask == ConnectSettings.Ask.ALWAYS
    failed = gate.failed(device) if request.GET.get("khan-cap") else None
    lacks = gate.lacks(device)
    # Mở khẩn cấp là bỏ qua một lớp bảo vệ nên luôn hỏi lại MFA.
    skip = not (always or failed or lacks) and is_fresh(request)
    task = id_param(request, "viec")
    initial = {"reason": Session.Reason.TASK, "task": task} if task else {}
    if change := id_param(request, "phieu"):
        initial = {"reason": Session.Reason.CHANGE, "change": change}
    is_emergency = bool(failed or lacks)
    named = {"skip_proof": skip, "initial": initial, "is_emergency": is_emergency}
    if is_web:
        form = OpenWebForm(request, device, **named)
    else:
        form = OpenForm(request, device, protocol, **named)
    copying = "cf", request.get_full_path(), f"Chép, dán khi mở {name} tới {device}", device.site_id
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data.get("copy"):
            # Chưa được duyệt thì xin trước, khỏi hỏi MFA vô ích.
            request.access.risky(*copying)
        if skip or prove(form, f"mở {name} tới {device}"):
            if not skip:
                remember(request)
            data = form.cleaned_data
            account = data.get("account")
            can_copy = request.access.rights.risk("cf", device.site_id) == FREE
            if data.get("copy"):
                request.access.spend(*copying)
                can_copy = True
            session = Session.objects.create(
                device=device,
                account=account,
                username=account.username if account else "",
                web_port=data.get("web_port"),
                is_plain=data.get("way") == OpenWebForm.PLAIN,
                kind=protocol,
                can_copy=can_copy or protocol == Session.Kind.SSH,
                user=request.user,
                reason=data["reason"],
                reason_text=data["reason_text"],
                task=data["task"] or (data["change"] and data["change"].task),
                change=data["change"],
                ip=client_ip(request),
                emergency=data.get("emergency", ""),
            )
            return redirect(session)
    context = {"device": device, "form": form, "skip": skip, "days": recording.KEEP_DAYS}
    context |= {"name": name, "protocol": protocol, "failed": failed, "lacks": lacks}
    context["can_back_up"] = gate.can_back_up(device)
    return render(request, "connect/open.html", context)


@require_POST
def host_key_forget(request, device_pk, pk):
    """Thiết bị đã thay hoặc cài lại. Lần nối sau hỏi xác nhận khoá mới."""
    key = get_object_or_404(HostKey, pk=pk, device=device_pk)
    with transaction.atomic():
        text = f"Bỏ {key.name} cũ của {key}: {key.fingerprint}"
        record(AuditEvent.Action.DELETE, text, obj=key.device)
        key.delete()
    messages.success(request, f"Đã bỏ {key.name} cũ. Lần mở tới sẽ hỏi xác nhận lại.")
    return redirect(key.device)


@never_cache
@require_safe
def session_list(request):
    rows = Session.objects.select_related("device", "user", "task", "change")
    done, query = rows.filter(ended_at__isnull=False), ""
    device = Device.objects.filter(pk=id_param(request, "thiet-bi")).first()
    if device:
        done, query = done.filter(device=device), f"thiet-bi={device.pk}"
    context = {
        "live": rows.live(),
        "page": Paginator(done, PER_PAGE).get_page(request.GET.get("trang")),
        "device": device,
        "query": query,
        "days": recording.KEEP_DAYS,
    }
    return render(request, "connect/session_list.html", context)


def _ask_stop(request, rows):
    names = [str(session) for session in rows]
    rows.update(stop_asked=True)
    if names:
        text = f"Yêu cầu ngắt {len(names)} phiên: {', '.join(names)}"
        record(AuditEvent.Action.CONNECT, text)
        messages.success(request, "Đã gửi lệnh ngắt, phiên đóng trong vài giây.")
    else:
        messages.info(request, "Không có phiên nào đang mở.")
    return redirect("ket-noi")


@require_POST
def stop(request, pk):
    rows = Session.objects.live().filter(pk=pk).select_related("device", "user")
    for session in rows:
        request.access.require_own("kn", session.device.site_id, session.user)
    return _ask_stop(request, rows)


@require_POST
def stop_all(request):
    return _ask_stop(request, Session.objects.live().select_related("device"))


def _task_title(session):
    if session.change:
        return str(session.change)[:200]
    return session.reason_text or f"{session.get_reason_display()} {session.device}"


@require_POST
def note(request, pk):
    """Ghi chú ở cạnh màn hình dòng lệnh, vào thẳng Sổ việc. Trả về một mẩu trang cho htmx."""
    form = NoteForm(request.POST)
    if not form.is_valid():
        return render(request, "connect/note_done.html", {"error": form.errors["text"][0]})
    text = form.cleaned_data["text"]
    with transaction.atomic():
        rows = Session.objects.select_for_update(of=("self",))
        session = get_object_or_404(rows.select_related("device__site"), pk=pk, user=request.user)
        if session.task_id is None:
            checking = session.reason == Session.Reason.ROUTINE
            session.task = Task.objects.create(
                kind=Kind.CHECK if checking else Kind.MAINTENANCE,
                title=_task_title(session),
                device=session.device,
                site=session.device.site,
                assignee=request.user,
                giver=request.user,
                is_started=True,
                worked_on=timezone.localdate(),
                start_time=timezone.localtime(session.asked_at).time().replace(second=0),
            )
            session.save(update_fields=["task"])
            # Các phiên sau của cùng phiếu ghi tiếp vào việc này.
            if session.change and session.change.task_id is None:
                session.change.task = session.task
                session.change.save()
        task = Task.objects.select_for_update(of=("self",)).get(pk=session.task_id)
        result = f"{task.result}\n{text}".strip()
        if task.is_closed or len(result) > Task._meta.get_field("result").max_length:
            task.notes.create(author=request.user, text=text)
        else:
            task.result, task.is_started = result, True
            task.save()
    return render(request, "connect/note_done.html", {"task": task})


@never_cache
@require_http_methods(["GET", "POST"])
def settings_edit(request):
    form = ConnectSettingsForm(request.POST or None, instance=ConnectSettings.load())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Đã lưu")
        return redirect("cai-dat-ket-noi")
    return render(request, "connect/settings.html", {"form": form})


def _mine(request, pk):
    rows = Session.objects.select_related("device", "account", "task", "change")
    return get_object_or_404(rows, pk=pk, user=request.user)


@never_cache
@require_safe
def session_page(request, pk):
    session = _mine(request, pk)
    nonce = secrets.token_urlsafe(16)
    # Ký tự điều khiển không nằm được trong thuộc tính HTML nên viết dạng số.
    keys = [(name, code.encode().hex()) for name, code in KEYS]
    context = {"session": session, "nonce": nonce, "days": recording.KEEP_DAYS, "keys": keys}
    context["can_read"] = gate.can_back_up(session.device)
    if session.kind == Session.Kind.SSH:
        platform = platform_of(session.device)
        context["has_safe_mode"] = platform == DeviceAccount.Platform.MIKROTIK
        context["tip"] = tip_for(platform)
    response = render(request, f"connect/session_{session.kind}.html", context)
    # Màn hình tự tạo thẻ style. Chỉ thẻ có đúng mã này được nhận, chỉ ở trang này.
    policy = CONTENT_SECURITY_POLICY.replace(
        "style-src 'self'", f"style-src 'self' 'nonce-{nonce}'"
    )
    if session.kind == Session.Kind.RDP:
        # IronRDP là WebAssembly nằm sẵn trong file js dạng data:. Vẫn cấm eval của JavaScript.
        policy = policy.replace("script-src 'self'", "script-src 'self' 'wasm-unsafe-eval'")
        policy = policy.replace("connect-src 'self'", "connect-src 'self' data:")
    response.headers["Content-Security-Policy"] = policy
    return response


@never_cache
@require_POST
def session_ticket(request, pk):
    session = _mine(request, pk)
    if not session.can_open:
        return JsonResponse({"error": "Phiên này đã mở rồi hoặc để quá lâu."}, status=409)
    return JsonResponse({"ticket": tickets.issue(session, request)})


@never_cache
@require_POST
def session_keep(request, pk):
    """Đang gõ trong phiên là đang thao tác, vì vậy kéo dài phiên đăng nhập như mở một trang."""
    if not _mine(request, pk).is_live:
        return HttpResponse(status=409)
    return HttpResponse(status=204)


def _recorded(pk):
    rows = Session.objects.select_related("device", "user", "task", "change")
    return get_object_or_404(rows, pk=pk, has_recording=True, ended_at__isnull=False)


@never_cache
@require_safe
def recording_page(request, pk):
    session = _recorded(pk)
    record(AuditEvent.Action.CONNECT, f"Xem bản ghi {session}", obj=session)
    return render(request, "connect/recording.html", {"session": session})


@never_cache
@require_safe
def recording_data(request, pk):
    """Các khung đã giải mã, trình duyệt dựng lại thành chữ. Mỗi khung: loại, 4 byte dài, dữ liệu.

    Khung cuối là e nếu bản ghi đủ, x nếu bị sửa. Không có khung cuối là bị cụt do mất điện.
    """
    session, body = _recorded(pk), bytearray()
    try:
        for kind, _, data in recording.read(session):
            body += kind + len(data).to_bytes(4) + data
    except recording.RecordingBroken:
        body += b"x" + bytes(4)
    except FileNotFoundError:
        return HttpResponse("Không tìm thấy bản ghi trên ổ đĩa của VM.", status=404)
    except (VaultProblem, SecretLost):
        return HttpResponse("Kho mật khẩu chưa sẵn sàng, thử lại sau một phút.", status=503)
    return HttpResponse(bytes(body), content_type="application/octet-stream")
