"""Chứng minh đúng là người đang giữ máy: mã MFA 6 số hoặc Face ID, vân tay.

Đăng nhập, xem mật khẩu, tạo mã dự phòng, đăng ký máy mới đều đi qua đây.
"""

import time

from django import forms

from . import mfa, passkeys
from .lock import LOCKED, fail, is_locked


class OnceInput(forms.HiddenInput):
    """Dữ liệu máy vừa ký chỉ dùng một lần, có lỗi thì không in lại vào trang."""

    def format_value(self, value):
        return None


class ProofForm(forms.Form):
    """passkey_ready, passkey_first: mẫu parts/passkey.html dùng để hiện, xếp chỗ cho nút."""

    code = forms.CharField(
        label="Mã 6 số trong ứng dụng xác thực",
        max_length=12,
        error_messages={"required": "Nhập mã 6 số"},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )
    passkey = forms.CharField(required=False, max_length=passkeys.MAX_ANSWER, widget=OnceInput)

    def __init__(self, request, user, is_sent=True, **kwargs):
        """is_sent=False: gửi trang lên để xem trước, chưa tới bước nhập mã."""
        is_sent = is_sent and request.method == "POST"
        super().__init__(request.POST if is_sent else None, **kwargs)
        self.request, self.user = request, user
        self.passkey_ready = passkeys.usable(user).exists()
        self.passkey_first = self.passkey_ready and passkeys.COOKIE in request.COOKIES
        if self.is_bound and self.data.get("passkey"):
            self.fields["code"].required = False


def prove(form, what=""):
    """Trả về thiết bị xác minh nếu đúng, None nếu sai. Lỗi gắn vào form, ghi vào nhật ký."""
    request, user = form.request, form.user
    suffix = f" khi {what}" if what else ""
    if is_locked(request, user.get_username()):
        form.add_error(None, LOCKED)
        return None
    if form.cleaned_data["passkey"]:
        reason, field = f"Sai chữ ký Face ID, vân tay{suffix}", None
        try:
            return passkeys.check(request, user, form.cleaned_data["passkey"])
        except passkeys.PasskeyProblem as problem:
            if not problem.is_attack:
                form.add_error(None, str(problem))
                return None
            text = str(problem)
    else:
        totp = mfa.totp_device(user)
        if problem := mfa.refusal(user, totp):
            form.add_error("code", problem)
            return None
        if device := mfa.check(user, totp, form.cleaned_data["code"]):
            return device
        reason, field = f"Sai mã MFA{suffix}", "code"
        text = "Mã chưa đúng. Mỗi mã chỉ dùng được một lần, chờ mã mới."
    fail(request, user, reason)
    locked = is_locked(request, user.get_username())
    form.add_error(None if locked else field, LOCKED if locked else text)
    return None


FRESH_SECONDS = 15 * 60
PROVED_AT = "xac_minh_luc"


def remember(request):
    """Ghi lại lúc vừa xác minh. Nằm trong phiên đăng nhập nên đăng xuất là mất."""
    request.session[PROVED_AT] = time.time()


def is_fresh(request):
    return 0 <= time.time() - request.session.get(PROVED_AT, 0) < FRESH_SECONDS
