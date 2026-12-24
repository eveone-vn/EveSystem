"""Nhập lại mật khẩu kèm mã MFA hoặc Face ID, vân tay trước khi làm việc nhạy cảm."""

from django import forms

from .lock import LOCKED, fail, is_locked
from .proof import ProofForm, prove


class ConfirmForm(ProofForm):
    password = forms.CharField(
        label="Mật khẩu đăng nhập của anh",
        max_length=256,
        strip=False,
        error_messages={"required": "Nhập mật khẩu"},
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    field_order = ("password", "code", "passkey")


def is_confirmed(form, what):
    """what: việc đang làm, ghi vào nhật ký khi nhập sai. Lỗi được gắn vào form."""
    if not form.is_valid():
        return False
    request, user = form.request, form.user
    if is_locked(request, user.get_username()):
        form.add_error(None, LOCKED)
        return False
    if not user.check_password(form.cleaned_data["password"]):
        fail(request, user, f"Sai mật khẩu khi {what}")
        form.add_error("password", "Mật khẩu chưa đúng")
        return False
    return prove(form, what) is not None
