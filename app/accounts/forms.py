from django import forms
from django.contrib.auth.password_validation import validate_password

from core.forms import nfc

from .confirm import ConfirmForm
from .models import Look


class LoginForm(forms.Form):
    username = forms.CharField(
        label="Tên đăng nhập",
        max_length=150,
        error_messages={"required": "Nhập tên đăng nhập"},
        widget=forms.TextInput(
            attrs={"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}
        ),
    )
    password = forms.CharField(
        label="Mật khẩu",
        max_length=256,
        strip=False,
        error_messages={"required": "Nhập mật khẩu"},
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class CodeForm(forms.Form):
    code = forms.CharField(
        label="Mã 6 số trong ứng dụng xác thực",
        max_length=12,
        error_messages={"required": "Nhập mã 6 số"},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )


class BackupCodeForm(forms.Form):
    code = forms.CharField(
        label="Mã dự phòng",
        max_length=20,
        help_text="Mỗi mã chỉ dùng được một lần.",
        error_messages={"required": "Nhập một mã dự phòng"},
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}
        ),
    )


class ChangePasswordForm(forms.Form):
    old = forms.CharField(
        label="Mật khẩu hiện tại",
        max_length=256,
        strip=False,
        error_messages={"required": "Nhập mật khẩu hiện tại"},
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    new = forms.CharField(
        label="Mật khẩu mới",
        max_length=256,
        strip=False,
        help_text="Từ 12 ký tự. Một câu dài dễ nhớ tốt hơn một từ phức tạp.",
        error_messages={"required": "Nhập mật khẩu mới"},
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    again = forms.CharField(
        label="Nhập lại mật khẩu mới",
        max_length=256,
        strip=False,
        error_messages={"required": "Nhập lại mật khẩu mới"},
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_new(self):
        value = self.cleaned_data["new"]
        validate_password(value, self.user)
        return value

    def clean(self):
        data = super().clean()
        if data.get("new") and data.get("again") and data["new"] != data["again"]:
            self.add_error("again", "Hai lần nhập mật khẩu mới chưa giống nhau")
        return data


class NewPasskeyForm(ConfirmForm):
    name = forms.CharField(
        label="Tên máy",
        max_length=64,
        help_text="Đặt tên dễ nhận ra để sau này gỡ đúng máy khi mất hoặc đổi máy.",
        error_messages={"required": "Đặt tên cho máy này"},
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    field_order = ("name", "password", "code", "passkey")

    def clean_name(self):
        return nfc(self.cleaned_data["name"])


class NameForm(forms.Form):
    """Chỉ đổi tên hiển thị. Tên đăng nhập giữ nguyên vì nhật ký kiểm toán ghi theo tên đó."""

    name = forms.CharField(
        label="Tên hiển thị",
        max_length=40,
        error_messages={"required": "Nhập tên hiển thị", "max_length": "Tên tối đa 40 ký tự"},
    )

    def clean_name(self):
        name = " ".join(nfc(self.cleaned_data["name"]).split())
        if not name.isprintable():
            raise forms.ValidationError("Tên có ký tự không hiện được")
        return name


class LookForm(forms.ModelForm):
    """Kiểm tra lựa chọn giao diện. Lưu ở đâu do core/look.py quyết định."""

    class Meta:
        model = Look
        exclude = ["user"]  # noqa: DJ006 (bảng này chỉ có lựa chọn của người dùng)

    def clean(self):
        data = super().clean()
        if data.get("light_from") and data.get("light_from") == data.get("dark_from"):
            self.add_error("dark_from", "Giờ nền tối phải khác giờ nền sáng")
        return data
