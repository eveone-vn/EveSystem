"""Nhập lại mật khẩu kèm mã MFA trước khi làm việc nhạy cảm, ví dụ xem mật khẩu SNMP."""

from django import forms

from . import mfa
from .lock import LOCKED, fail, is_locked


class ConfirmForm(forms.Form):
    password = forms.CharField(
        label="Mật khẩu đăng nhập của anh",
        max_length=256,
        strip=False,
        error_messages={"required": "Nhập mật khẩu"},
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    code = forms.CharField(
        label="Mã MFA 6 số",
        max_length=12,
        error_messages={"required": "Nhập mã 6 số"},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )


def is_confirmed(request, form, what):
    """what: việc đang làm, ghi vào nhật ký khi nhập sai. Lỗi được gắn vào form."""
    if not form.is_valid():
        return False
    user = request.user
    device = mfa.totp_device(user)
    if is_locked(request, user.get_username()):
        form.add_error(None, LOCKED)
    elif not user.check_password(form.cleaned_data["password"]):
        fail(request, user, f"Sai mật khẩu khi {what}")
        form.add_error("password", "Mật khẩu chưa đúng")
    elif problem := mfa.refusal(user, device):
        form.add_error("code", problem)
    elif not mfa.check(user, device, form.cleaned_data["code"]):
        fail(request, user, f"Sai mã MFA khi {what}")
        form.add_error("code", "Mã chưa đúng. Mỗi mã chỉ dùng được một lần, chờ mã mới.")
    else:
        return True
    return False
