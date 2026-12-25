import time
from base64 import b32encode

import segno
from django.contrib import messages
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)
from django.contrib.auth.decorators import login_not_required
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from core.net import host_is_ip
from core.pictures import PhotoProblem

from . import avatars, mfa, passkeys
from .confirm import is_confirmed
from .forms import (
    BackupCodeForm,
    ChangePasswordForm,
    CodeForm,
    LoginForm,
    NameForm,
    NewPasskeyForm,
)
from .lock import LOCKED, fail, is_locked
from .middleware import SIGNED_IN_AT
from .models import Avatar, Passkey
from .places import bind, has_moved, remember_place
from .proof import ProofForm, prove
from .signals import passkey_added, password_changed

PENDING = "cho_mfa"
PENDING_SECONDS = 10 * 60
# Đã nhập đúng mật khẩu kèm mã, đang chờ máy quét khuôn mặt, vân tay để đăng ký.
NEW_PASSKEY = "dang_ky_may"
NEW_PASSKEY_SECONDS = 5 * 60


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
    bind(request)
    remember_place(user, request)
    return next_url


@never_cache
@require_http_methods(["GET", "POST"])
def moved_view(request):
    """Giữa phiên mà đổi địa chỉ, đổi trình duyệt thì hỏi lại MFA."""
    target = _safe_next(request, request.POST.get("next") or request.GET.get("next") or "")
    target = target or resolve_url("home")
    if not has_moved(request):
        return redirect(target)
    form = ProofForm(request, request.user)
    if request.method == "POST" and form.is_valid() and prove(form, "đổi máy giữa phiên"):
        bind(request)
        remember_place(request.user, request)
        record(AuditEvent.Action.MFA, "Xác minh lại vì phiên chuyển sang máy, mạng khác")
        return redirect(target)
    return render(request, "accounts/moved.html", {"form": form, "next": target})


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
        if not is_locked(request, username):
            user = authenticate(request, **form.cleaned_data)
        if user is not None:
            request.session.cycle_key()
            request.session[PENDING] = {"user": user.pk, "at": time.time(), "next": next_url}
            return redirect("nhap-ma" if mfa.totp_device(user) else "cai-mfa")
        form.add_error(
            None,
            LOCKED if is_locked(request, username) else "Tên đăng nhập hoặc mật khẩu chưa đúng",
        )
    return render(request, "accounts/login.html", {"form": form, "next": next_url})


@login_not_required
@never_cache
@require_http_methods(["GET", "POST"])
def code_view(request):
    user = _pending_user(request)
    if user is None:
        return redirect("dang-nhap")
    if mfa.totp_device(user) is None:
        return redirect("cai-mfa")
    if (request.POST.get("cach") or request.GET.get("cach")) == "du-phong":
        return _backup_code(request, user)
    form = ProofForm(request, user)
    if request.method == "POST" and form.is_valid() and (device := prove(form)):
        response = redirect(_finish(request, user, device))
        return passkeys.remember(response) if isinstance(device, Passkey) else response
    return render(request, "accounts/code.html", {"form": form})


def _backup_code(request, user):
    device = mfa.backup_device(user)
    form = BackupCodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if is_locked(request, user.get_username()):
            form.add_error(None, LOCKED)
        elif problem := mfa.refusal(user, device):
            form.add_error("code", problem)
        elif mfa.check(user, device, form.cleaned_data["code"]):
            next_url = _finish(request, user, device)
            left = mfa.codes_left(user)
            record(AuditEvent.Action.MFA, f"Dùng một mã dự phòng, còn {left} mã")
            messages.warning(request, f"Còn {left} mã dự phòng. Tạo bộ mới trong Cài đặt.")
            return redirect(next_url)
        else:
            fail(request, user, "Sai mã dự phòng")
            locked = is_locked(request, user.get_username())
            form.add_error(None if locked else "code", LOCKED if locked else "Mã chưa đúng")
    return render(request, "accounts/code.html", {"form": form, "backup": True})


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
            verified.save(update_fields=["confirmed"])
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
        if is_locked(request, name):
            form.add_error(None, LOCKED)
        elif not user.check_password(form.cleaned_data["old"]):
            fail(request, user, "Sai mật khẩu hiện tại khi đổi mật khẩu")
            form.add_error("old", "Mật khẩu hiện tại chưa đúng")
        else:
            user.set_password(form.cleaned_data["new"])
            user.save()
            # Giữ phiên này, mọi phiên khác bị đăng xuất vì mật khẩu đã đổi.
            update_session_auth_hash(request, user)
            password_changed.send(sender=type(user), user=user)
            messages.success(request, "Đã đổi mật khẩu. Các máy khác phải đăng nhập lại.")
            return redirect("cai-dat")
    return render(request, "accounts/password.html", {"form": form})


@never_cache
@require_http_methods(["GET", "POST"])
def backup_codes_view(request):
    form = ProofForm(request, request.user)
    if request.method == "POST" and form.is_valid() and prove(form, "tạo mã dự phòng"):
        codes = mfa.new_backup_codes(request.user)
        record(AuditEvent.Action.MFA, "Tạo lại 8 mã dự phòng, bộ cũ hết hiệu lực")
        context = {"codes": codes, "next": resolve_url("xac-minh")}
        return render(request, "accounts/codes.html", context)
    return render(request, "accounts/backup_codes.html", {"form": form})


@login_not_required
@never_cache
@require_POST
def passkey_ask(request):
    """Nút Face ID, vân tay gọi vào đây, dùng chung cho lúc đăng nhập, lúc xác minh lại."""
    user = request.user if request.user.is_authenticated else _pending_user(request)
    options = passkeys.ask(request, user) if user else None
    if options is None:
        return JsonResponse({"loi": "Phiên đã hết. Tải lại trang rồi thử lại."}, status=403)
    return JsonResponse(options)


@never_cache
@require_safe
def passkey_list(request):
    context = {
        "passkeys": Passkey.objects.filter(user=request.user),
        "codes_left": mfa.codes_left(request.user),
        "by_ip": host_is_ip(),
        "current": getattr(request.user.otp_device, "persistent_id", ""),
    }
    return render(request, "accounts/passkeys.html", context)


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def passkey_new(request):
    """Bước 1: đặt tên máy, nhập mật khẩu kèm mã. Có phiên mở sẵn cũng không tự thêm được máy."""
    if host_is_ip():
        return redirect("xac-minh")
    if Passkey.objects.filter(user=request.user).count() >= passkeys.MAX_PER_USER:
        messages.error(request, f"Đã đủ {passkeys.MAX_PER_USER} máy. Gỡ máy không dùng nữa trước.")
        return redirect("xac-minh")
    name = passkeys.guess_name(request.headers.get("User-Agent", ""))
    form = NewPasskeyForm(request, request.user, initial={"name": name})
    if request.method == "POST" and is_confirmed(form, "đăng ký máy xác minh"):
        request.session[NEW_PASSKEY] = {"name": form.cleaned_data["name"], "at": time.time()}
        return redirect("xac-minh-quet")
    return render(request, "accounts/passkey_new.html", {"form": form})


def _new_passkey(request):
    state = request.session.get(NEW_PASSKEY)
    if not state or time.time() - state["at"] > NEW_PASSKEY_SECONDS:
        return None
    return state["name"]


@never_cache
@require_POST
def passkey_new_ask(request):
    if _new_passkey(request) is None:
        return JsonResponse({"loi": "Đã quá 5 phút. Quay lại nhập mật khẩu từ đầu."}, status=403)
    return JsonResponse(passkeys.ask_new(request, request.user))


@never_cache
@require_http_methods(["GET", "POST"])
def passkey_scan(request):
    """Bước 2: máy hỏi khuôn mặt, vân tay rồi gửi khoá công khai lên."""
    name = _new_passkey(request)
    if name is None:
        messages.warning(request, "Đã quá 5 phút. Nhập lại mật khẩu để đăng ký.")
        return redirect("xac-minh-them")
    problem = ""
    if request.method == "POST":
        answer = request.POST.get("passkey", "")[: passkeys.MAX_ANSWER]
        try:
            passkey = passkeys.add(request, request.user, name, answer)
        except passkeys.PasskeyProblem as error:
            problem = str(error)
        else:
            del request.session[NEW_PASSKEY]
            record(AuditEvent.Action.MFA, f"Đăng ký máy xác minh {name}, {passkey.how}")
            passkey_added.send(sender=Passkey, passkey=passkey)
            messages.success(request, f"Đã đăng ký {name}. Lần đăng nhập tới dùng được ngay.")
            return passkeys.remember(redirect("xac-minh"))
    return render(request, "accounts/passkey_scan.html", {"name": name, "problem": problem})


@never_cache
@require_http_methods(["GET", "POST"])
def passkey_delete(request, pk):
    passkey = get_object_or_404(Passkey, pk=pk, user=request.user)
    is_current = getattr(request.user.otp_device, "persistent_id", "") == passkey.persistent_id
    if request.method == "POST":
        with transaction.atomic():
            record(AuditEvent.Action.MFA, f"Gỡ máy xác minh {passkey.name}, {passkey.how}")
            passkey.delete()
        messages.success(request, f"Đã gỡ {passkey.name}, máy đó không xác minh được nữa")
        return redirect("xac-minh")
    context = {"passkey": passkey, "is_current": is_current}
    return render(request, "accounts/passkey_delete.html", context)


@never_cache
@require_safe
def avatar_file(request):
    """Ảnh của chính người đang đăng nhập, vì vậy địa chỉ không cần mã tài khoản."""
    avatar = get_object_or_404(Avatar, user=request.user)
    return HttpResponse(bytes(avatar.content), content_type="image/jpeg")


def _back(request):
    """Sửa từ menu tài khoản thì ở lại trang đang xem."""
    return redirect(_safe_next(request, request.POST.get("tiep", "")) or "cai-dat")


@require_POST
def name_save(request):
    form = NameForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["name"][0])
        return _back(request)
    user = request.user
    user.first_name = form.cleaned_data["name"]
    # Bảng người dùng được theo dõi sẵn, nhật ký kiểm toán tự ghi tên cũ, tên mới.
    user.save(update_fields=["first_name"])
    messages.success(request, "Đã đổi tên hiển thị")
    return _back(request)


@require_POST
def avatar_save(request):
    upload = request.FILES.get("photo")
    try:
        if upload is None:
            raise PhotoProblem("Chọn một ảnh trước khi lưu")
        content = avatars.clean(upload)
    except PhotoProblem as problem:
        messages.error(request, str(problem))
    else:
        with transaction.atomic():
            Avatar.objects.update_or_create(user=request.user, defaults={"content": content})
            record(AuditEvent.Action.UPDATE, "Đổi ảnh đại diện", obj=request.user)
        messages.success(request, "Đã đổi ảnh đại diện")
    return _back(request)


@require_POST
def avatar_delete(request):
    with transaction.atomic():
        deleted, _ = Avatar.objects.filter(user=request.user).delete()
        if deleted:
            record(AuditEvent.Action.UPDATE, "Xoá ảnh đại diện", obj=request.user)
    messages.success(request, "Đã xoá ảnh đại diện")
    return _back(request)
