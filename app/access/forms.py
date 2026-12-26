import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone

from core.forms import NfcMixin
from inventory.models import Site

from .models import Member, Role

LOGIN = re.compile(r"[a-z0-9][a-z0-9._-]{2,29}")


def _day(**kwargs):
    widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    return forms.DateField(required=False, widget=widget, **kwargs)


class PersonForm(NfcMixin, forms.ModelForm):
    """Tên, email nằm ở tài khoản, phần còn lại nằm ở Member."""

    name = forms.CharField(
        label="Họ tên", max_length=150, error_messages={"required": "Nhập họ tên"}
    )
    email = forms.EmailField(
        label="Email nhận tài khoản",
        error_messages={"required": "Nhập email", "invalid": "Email chưa đúng"},
    )
    username = forms.CharField(
        label="Tên đăng nhập",
        max_length=30,
        help_text="Chữ thường không dấu, số, dấu chấm. Ví dụ: an.nguyen",
        error_messages={"required": "Nhập tên đăng nhập"},
        widget=forms.TextInput(attrs={"autocomplete": "off", "autocapitalize": "none"}),
    )
    sites = forms.ModelMultipleChoiceField(
        Site.objects.all(),
        required=False,
        label="Chi nhánh được giao",
        widget=forms.CheckboxSelectMultiple,
    )
    ends_on = _day(
        label="Tài khoản hết hạn", help_text="Dùng tới hết ngày này. Bỏ trống nếu làm lâu dài."
    )

    class Meta:
        model = Member
        fields = ["job", "role", "sites", "is_everywhere", "ends_on"]
        labels = {"job": "Chức danh"}
        widgets = {"role": forms.RadioSelect}

    field_order = ("name", "email", "username", "job")
    # Trang sửa chia hai phần, mỗi phần một form.
    PLACES = {"role", "sites", "is_everywhere"}

    def __init__(self, *args, only=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].empty_label = None
        self.fields["role"].error_messages["required"] = "Chọn vai trò"
        self.fields["is_everywhere"].label = "Mọi chi nhánh, gồm cả chi nhánh thêm về sau"
        if self.instance.pk:
            user = self.instance.user
            del self.fields["username"]
            self.initial |= {"name": user.first_name, "email": user.email}
        if only is not None:
            for name in set(self.fields) - only:
                del self.fields[name]

    def clean_username(self):
        value = self.cleaned_data["username"].lower()
        if not LOGIN.fullmatch(value):
            raise forms.ValidationError("Chỉ dùng chữ thường không dấu, số, dấu chấm, từ 3 ký tự")
        if get_user_model().objects.filter(username__iexact=value).exists():
            raise forms.ValidationError("Tên đăng nhập này đã có")
        return value

    def clean_email(self):
        value = self.cleaned_data["email"]
        same = get_user_model().objects.filter(email__iexact=value)
        if same.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Email này đang dùng cho tài khoản khác")
        return value

    def clean_ends_on(self):
        value = self.cleaned_data["ends_on"]
        if value and value < timezone.localdate():
            raise forms.ValidationError("Ngày này đã qua")
        return value

    def clean(self):
        data = super().clean()
        if "sites" in self.fields and not data.get("is_everywhere") and not data.get("sites"):
            self.add_error("sites", "Chọn ít nhất một chi nhánh")
        return data


class RoleForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Role
        fields = ["name", "note"]
        error_messages = {"name": {"required": "Nhập tên vai trò"}}

    def clean_name(self):
        name = self.cleaned_data["name"]
        same = Role.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists()
        if same or name.lower() == "super admin":
            raise forms.ValidationError("Tên này đã có")
        return name


class ReasonForm(NfcMixin, forms.Form):
    reason = forms.CharField(
        label="Lý do",
        max_length=300,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Ghi lý do để người duyệt biết"},
    )


class TemporaryForm(forms.Form):
    password = forms.CharField(
        label="Mật khẩu tạm trong email",
        max_length=256,
        error_messages={"required": "Nhập mật khẩu tạm"},
        widget=forms.TextInput(attrs={"autocomplete": "off", "autocapitalize": "none"}),
    )


class NewPasswordForm(forms.Form):
    new = forms.CharField(
        label="Mật khẩu mới",
        max_length=256,
        strip=False,
        help_text="Từ 12 ký tự. Từ lúc này không ai khác biết mật khẩu, kể cả quản trị viên.",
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
        if self.user.check_password(value):
            raise forms.ValidationError("Chọn mật khẩu khác mật khẩu tạm")
        return value

    def clean(self):
        data = super().clean()
        if data.get("new") and data.get("again") and data["new"] != data["again"]:
            self.add_error("again", "Hai lần nhập mật khẩu mới chưa giống nhau")
        return data
