import re

from django import forms

from .checks import IDLE_DAYS

NAME = re.compile(r"(?:[A-Za-z0-9._-]{1,60}\\)?[A-Za-z0-9._-]{1,60}(?:@[A-Za-z0-9.-]{1,100})?")
POINT = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,59}")


def password_field(label):
    return forms.CharField(
        label=label,
        max_length=200,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
        error_messages={"required": "Nhập mật khẩu"},
    )


class ControllerForm(forms.Form):
    """Khai báo cách vào DC. Mật khẩu chỉ dùng để thử ngay, không lưu."""

    port = forms.IntegerField(label="Cổng WinRM có HTTPS", min_value=1, max_value=65535)
    mark = forms.CharField(
        label="Vân tay chứng chỉ của DC",
        max_length=200,
        required=False,
        help_text="Để trống rồi bấm Thử kết nối, EveSystem hiện vân tay đang thấy để so với DC.",
    )
    read_point = forms.CharField(label="Điểm kết nối JEA để kiểm tra", max_length=60)
    read_user = forms.CharField(
        label="Tài khoản kiểm tra", max_length=100, help_text="Ví dụ CONGTY\\svc-eve-adread"
    )
    read_password = password_field("Mật khẩu tài khoản kiểm tra")
    unlock_point = forms.CharField(
        label="Điểm kết nối JEA để mở khoá", max_length=60, required=False
    )
    unlock_user = forms.CharField(
        label="Tài khoản mở khoá",
        max_length=100,
        required=False,
        help_text="Ví dụ CONGTY\\svc-eve-adunlock",
    )
    unlock_password = password_field("Mật khẩu tài khoản mở khoá")

    def __init__(self, controller, data=None):
        names = ("port", "read_point", "read_user", "unlock_point", "unlock_user")
        initial = {name: getattr(controller, name) for name in names}
        initial["mark"] = ":".join(re.findall("..", controller.mark)).upper()
        super().__init__(data, initial=initial)
        self.fields["unlock_password"].required = False

    def clean_mark(self):
        """Dán kiểu nào cũng nhận: có dấu hai chấm, dấu cách, chữ hoa."""
        mark = re.sub(r"[\s:.-]", "", self.cleaned_data["mark"]).lower()
        if mark and not re.fullmatch(r"[0-9a-f]{64}", mark):
            raise forms.ValidationError("Vân tay SHA-256 gồm 64 ký tự 0 tới 9, A tới F")
        return mark

    def _checked(self, name, pattern):
        value = self.cleaned_data[name]
        if value and not pattern.fullmatch(value):
            raise forms.ValidationError("Chỉ dùng chữ không dấu, số, dấu chấm, gạch ngang")
        return value

    def clean_read_point(self):
        return self._checked("read_point", POINT)

    def clean_unlock_point(self):
        return self._checked("unlock_point", POINT)

    def clean_read_user(self):
        return self._checked("read_user", NAME)

    def clean_unlock_user(self):
        return self._checked("unlock_user", NAME)

    def clean(self):
        data = super().clean()
        if data.get("unlock_user"):
            if not data.get("unlock_password"):
                self.add_error("unlock_password", "Nhập mật khẩu")
            if not data.get("unlock_point"):
                self.add_error("unlock_point", "Ghi tên điểm kết nối")
            if data["unlock_user"].lower() == (data.get("read_user") or "").lower():
                self.add_error("unlock_user", "Phải khác tài khoản kiểm tra")
        return data

    @property
    def settings(self):
        """Phần được lưu khi thử đạt."""
        names = ("port", "mark", "read_point", "read_user", "unlock_point", "unlock_user")
        return {name: self.cleaned_data[name] for name in names}

    @property
    def passwords(self):
        found = {"read": self.cleaned_data["read_password"]}
        if self.cleaned_data["unlock_user"]:
            found["unlock"] = self.cleaned_data["unlock_password"]
        return found


class CheckForm(forms.Form):
    idle_days = forms.TypedChoiceField(
        label="Coi là lâu không dùng khi không đăng nhập quá",
        coerce=int,
        choices=IDLE_DAYS,
        initial=90,
        help_text="AD chỉ cập nhật ngày đăng nhập sau 9 tới 14 ngày, nên số này là gần đúng.",
    )
    password = password_field("Mật khẩu")

    def __init__(self, controller, data=None):
        super().__init__(data)
        self.fields["password"].label = f"Mật khẩu của {controller.read_user}"


class PasswordForm(forms.Form):
    """Ở trang duyệt chạy kịch bản Active Directory."""

    ad_password = password_field("Mật khẩu")

    def __init__(self, names, data=None):
        super().__init__(data)
        field = self.fields["ad_password"]
        field.label = f"Mật khẩu của {', '.join(sorted(names))}"
        field.help_text = "Dùng cho đúng lần chạy này, không lưu, không gửi AI."
