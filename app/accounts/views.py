import time
from base64 import b32encode

import segno
from axes.handlers.proxy import AxesProxyHandler
from django.contrib import messages
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.signals import user_login_failed
from django.shortcuts import redirect, render, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from audit.log import record
from audit.models import AuditEvent

from . import mfa
from .forms import BackupCodeForm, ChangePasswordForm, CodeForm, LoginForm
from .middleware import SIGNED_IN_AT

PENDING = "cho_mfa"
PENDING_SECONDS = 10 * 60
LOCKED = "Đã nhập sai 5 lần. Chờ 15 phút rồi đăng nhập lại."


def _is_locked(request, username):
    return AxesProxyHandler.is_locked(request, {"username": username})


def _safe_next(request, url):
    if url_has_allowed_host_and_scheme(url, {request.get_host()}, require_https=True):
        return url
    return ""


def _pending_user(request):
    """Người đã đúng mật khẩu nhưng chưa qua MFA."""
    state = request.session.get(PENDING)
    if not state or time.time() - state["at"] > PENDING_SECONDS:
        return None
    return get_user_model().objects.filter(pk=state["user"], is_active=True).first()


def _finish(request, user, device):
    next_url = request.session.pop(PENDING, {}).get("next") or resolve_url("home")
    user.otp_device = device
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session[SIGNED_IN_AT] = int(time.time())
    return next_url


def _fail(request, user, reason):
    request.login_failure = reason
    user_login_failed.send(
        sender=__name__, credentials={"username": user.get_username()}, request=request
    )


@login_not_required
@never_cache
@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")
    next_url = _safe_next(request, request.POST.get("next") or request.GET.get("next") or "")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"]
        user = None
        if not _is_locked(request, username):
            user = authenticate(request, **form.cleaned_data)
        if user is not None:
            request.session.cycle_key()
            request.session[PENDING] = {"user": user.pk, "at": time.time(), "next": next_url}
            return redirect("nhap-ma" if mfa.totp_device(user) else "cai-mfa")
        form.add_error(
            None,
            LOCKED if _is_locked(request, username) else "Tên đăng nhập hoặc mật khẩu chưa đúng",
        )
    return render(request, "accounts/login.html", {"form": form, "next": next_url})


@login_not_required
@never_cache
@require_http_methods(["GET", "POST"])
def code_view(request):
    user = _pending_user(request)
    if user is None:
        return redirect("dang-nhap")
    totp = mfa.totp_device(user)
    if totp is None:
        return redirect("cai-mfa")
    backup = (request.POST.get("cach") or request.GET.get("cach")) == "du-phong"
    device = mfa.backup_device(user) if backup else totp
    form = (BackupCodeForm if backup else CodeForm)(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if _is_locked(request, user.get_username()):
            form.add_error(None, LOCKED)
        elif problem := mfa.refusal(user, device):
            form.add_error("code", problem)
        elif mfa.check(user, device, form.cleaned_data["code"]):
            next_url = _finish(request, user, device)
            if backup:
                left = mfa.codes_left(user)
                record(AuditEvent.Action.MFA, f"Dùng một mã dự phòng, còn {left} mã")
                messages.warning(request, f"Còn {left} mã dự phòng. Tạo bộ mới trong Cài đặt.")
            return redirect(next_url)
        else:
            _fail(request, user, "Sai mã dự phòng" if backup else "Sai mã MFA")
            locked = _is_locked(request, user.get_username())
            form.add_error(None if locked else "code", LOCKED if locked else "Mã chưa đúng")
    return render(request, "accounts/code.html", {"form": form, "backup": backup})


@login_not_required
@never_cache
@require_http_methods(["GET", "POST"])
def setup_view(request):
    """Lần đăng nhập đầu tiên: quét mã QR, nhập thử một mã rồi nhận mã dự phòng."""
    user = _pending_user(request)
    if user is None:
        return redirect("home" if request.user.is_authenticated else "dang-nhap")
    if mfa.totp_device(user):
        return redirect("nhap-ma")
    device = mfa.pending_device(user)
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if problem := mfa.refusal(user, device):
            form.add_error("code", problem)
        elif verified := mfa.check(user, device, form.cleaned_data["code"]):
            verified.confirmed = True
            verified.save()
            codes = mfa.new_backup_codes(user)
            next_url = _finish(request, user, verified)
            record(AuditEvent.Action.MFA, "Bật MFA, tạo 8 mã dự phòng")
            return render(request, "accounts/codes.html", {"codes": codes, "next": next_url})
        else:
            form.add_error("code", "Mã chưa đúng. Kiểm tra giờ trên điện thoại rồi thử lại.")
    qr = segno.make(device.config_url, error="m").svg_data_uri(scale=5, border=3, light="#fff")
    key = b32encode(device.bin_key).decode().rstrip("=")
    return render(
        request,
        "accounts/setup.html",
        {"form": form, "qr": qr, "key": " ".join(key[i : i + 4] for i in range(0, len(key), 4))},
    )


@require_POST
def logout_view(request):
    logout(request)
    return redirect("dang-nhap")


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def password_view(request):
    form = ChangePasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = request.user
        name = user.get_username()
        if _is_locked(request, name):
            form.add_error(None, LOCKED)
        elif not user.check_password(form.cleaned_data["old"]):
            _fail(request, user, "Sai mật khẩu hiện tại khi đổi mật khẩu")
            form.add_error("old", "Mật khẩu hiện tại chưa đúng")
        else:
            user.set_password(form.cleaned_data["new"])
            user.save()
            # Giữ phiên này, mọi phiên khác bị đăng xuất vì mật khẩu đã đổi.
            update_session_auth_hash(request, user)
            messages.success(request, "Đã đổi mật khẩu. Các máy khác phải đăng nhập lại.")
            return redirect("cai-dat")
    return render(request, "accounts/password.html", {"form": form})


def confirm_code(request, form, reason):
    """Hỏi lại mã MFA trước một việc nhạy cảm. Đúng mã mới trả True, sai thì ghi lỗi vào form."""
    if request.method != "POST" or not form.is_valid():
        return False
    device = mfa.totp_device(request.user)
    if _is_locked(request, request.user.get_username()):
        form.add_error(None, LOCKED)
    elif problem := mfa.refusal(request.user, device):
        form.add_error("code", problem)
    elif mfa.check(request.user, device, form.cleaned_data["code"]):
        return True
    else:
        _fail(request, request.user, reason)
        form.add_error("code", "Mã chưa đúng")
    return False


@never_cache
@require_http_methods(["GET", "POST"])
def backup_codes_view(request):
    form = CodeForm(request.POST or None)
    if confirm_code(request, form, "Sai mã MFA khi tạo mã dự phòng"):
        codes = mfa.new_backup_codes(request.user)
        record(AuditEvent.Action.MFA, "Tạo lại 8 mã dự phòng, bộ cũ hết hiệu lực")
        return render(
            request, "accounts/codes.html", {"codes": codes, "next": resolve_url("cai-dat")}
        )
    return render(request, "accounts/backup_codes.html", {"form": form})
