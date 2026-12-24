import ipaddress
import re

from django import forms
from django.core.validators import MaxValueValidator, MinValueValidator

from core.forms import NfcMixin

from .models import Greenbone

LAN = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
MARK = re.compile(r"[0-9a-f]{64}")
MACHINE = ("host", "port", "mark")


class GreenboneForm(NfcMixin, forms.ModelForm):
    password = forms.CharField(
        label="Mật khẩu",
        required=False,
        max_length=200,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
    )

    class Meta:
        model = Greenbone
        fields = ["host", "port", "mark", "username"]
        help_texts = {
            "host": "IP nội bộ, nên đặt tĩnh.",
            "mark": "Bộ cài in ra 64 ký tự, có dấu hai chấm hay không đều được.",
        }
        error_messages = {
            "host": {"required": "Nhập IP của VM Greenbone", "invalid": "IP chưa đúng"},
            "port": {"required": "Nhập cổng", "invalid": "Cổng là một số"},
            "mark": {"required": "Dán vân tay chứng chỉ"},
            "username": {"required": "Nhập tài khoản"},
        }

    field_order = ["host", "port", "mark", "username", "password"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # openssl in kèm dấu hai chấm nên dài hơn 64 ký tự.
        self.fields["mark"] = forms.CharField(
            label="Vân tay chứng chỉ (SHA-256)",
            max_length=120,
            help_text=self.fields["mark"].help_text,
            widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
            error_messages={"required": "Dán vân tay chứng chỉ"},
        )
        self.order_fields(self.field_order)
        self.fields["port"].validators += [
            MinValueValidator(1, "Cổng từ 1 tới 65535"),
            MaxValueValidator(65535, "Cổng từ 1 tới 65535"),
        ]
        if self.instance.pk:
            self.fields["password"].label += ", đã lưu mã hoá"
            self.fields["password"].help_text = "Để trống thì giữ mật khẩu đang dùng."

    def clean_host(self):
        host = self.cleaned_data["host"]
        if not any(ipaddress.ip_address(host) in network for network in LAN):
            raise forms.ValidationError("Chỉ nhận IP nội bộ")
        return host

    def clean_mark(self):
        mark = re.sub(r"[:\s]", "", self.cleaned_data["mark"]).lower()
        if not MARK.fullmatch(mark):
            raise forms.ValidationError("Vân tay SHA-256 gồm 64 ký tự 0 tới 9, a tới f")
        return mark

    def clean(self):
        data = super().clean()
        if not self.errors and not data["password"]:
            # Đổi máy mà giữ mật khẩu cũ thì mật khẩu đó bị gửi sang máy mới.
            if self.instance.pk is None:
                self.add_error("password", "Nhập mật khẩu")
            elif any(data[name] != getattr(self.instance, name) for name in MACHINE):
                self.add_error("password", "Đổi máy hoặc chứng chỉ thì nhập lại mật khẩu")
        return data

    def save(self, commit=True):
        if password := self.cleaned_data["password"]:
            self.instance.set_password(password)
        return super().save(commit)
