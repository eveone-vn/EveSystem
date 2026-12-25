import ipaddress

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from accounts.forms import CodeForm, LoginForm
from core.forms import NfcMixin

from .layout import BadLayout, clean
from .models import NUMBERS, Screen, Viewer

MAX_NETWORKS = 20


class WallLoginForm(LoginForm, CodeForm):
    """Cả ba mục nằm trên một trang, nên không lộ ra tên hay mật khẩu đã đúng hay chưa."""

    number = forms.TypedChoiceField(
        label="Mở màn hình",
        coerce=int,
        choices=[(number, f"Màn hình {number}") for number in NUMBERS],
        error_messages={"required": "Chọn màn hình", "invalid_choice": "Chọn màn hình"},
    )
    field_order = ("username", "password", "code", "number")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code"].required = False
        self.fields["code"].help_text = "Tài khoản đã tắt MFA thì để trống."


class ViewerForm(NfcMixin, forms.ModelForm):
    networks = forms.CharField(
        label="IP được phép mở",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "spellcheck": "false"}),
        help_text="Mỗi dòng một IP hoặc một dải, ví dụ 10.10.0.21 hoặc 10.10.0.0/24."
        " Để trống thì máy nào trong mạng nội bộ cũng mở được.",
    )

    class Meta:
        model = Viewer
        fields = ["note", "networks"]
        labels = {"note": "Dùng ở đâu"}
        help_texts = {"note": "Ví dụ: tivi phòng IT, mini PC phòng trực."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["networks"] = "\n".join(self.instance.networks)

    def clean_networks(self):
        found = []
        for text in self.cleaned_data["networks"].replace(",", " ").split():
            try:
                network = ipaddress.ip_network(text, strict=False)
            except ValueError:
                raise forms.ValidationError(f"{text} không phải là IP hoặc dải IP") from None
            one = network.num_addresses == 1
            found.append(str(network.network_address) if one else str(network))
        if len(found) > MAX_NETWORKS:
            raise forms.ValidationError(f"Khai tối đa {MAX_NETWORKS} dòng")
        return list(dict.fromkeys(found))

    def clean(self):
        data = super().clean()
        if self.instance.pk and not self.instance.needs_code and "networks" in data:
            trial = Viewer(networks=data["networks"])
            if not trial.is_narrow:
                self.add_error(
                    "networks",
                    "Tài khoản này đang tắt MFA nên phải giới hạn IP, dải rộng nhất là /24."
                    " Muốn mở rộng thì bật lại MFA trước.",
                )
        return data


class NewPasswordForm(forms.Form):
    password = forms.CharField(
        label="Mật khẩu",
        max_length=256,
        strip=False,
        help_text="Từ 12 ký tự, khác mật khẩu của mọi tài khoản đang dùng.",
        error_messages={"required": "Nhập mật khẩu"},
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        value = self.cleaned_data["password"]
        validate_password(value, self.user)
        return value


class NewViewerForm(NewPasswordForm, ViewerForm):
    username = forms.CharField(
        label="Tên đăng nhập",
        max_length=64,
        error_messages={"required": "Đặt tên đăng nhập"},
        validators=[get_user_model().username_validator],
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}
        ),
    )
    field_order = ("username", "password", "note", "networks")

    class Meta(ViewerForm.Meta):
        pass

    def clean_username(self):
        name = self.cleaned_data["username"]
        if get_user_model().objects.filter(username__iexact=name).exists():
            raise forms.ValidationError("Tên này đã có tài khoản khác dùng")
        self.user = get_user_model()(username=name)
        return name


class ScreenForm(NfcMixin, forms.ModelForm):
    layout = forms.JSONField(widget=forms.HiddenInput, error_messages={"required": "Bố cục trống"})

    class Meta:
        model = Screen
        exclude = ["number"]  # noqa: DJ006 (số màn hình là khoá, không sửa)
        labels = {"site": "Địa điểm", "title": "Tên trên màn hình"}
        widgets = {
            name: forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
            for name in ("sound_from", "sound_to", "dim_from", "dim_to")
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["site"].empty_label = "Mọi địa điểm"

    def clean_layout(self):
        try:
            return clean(self.cleaned_data["layout"])
        except BadLayout as problem:
            raise forms.ValidationError(str(problem)) from None
