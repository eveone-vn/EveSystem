from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_ssh_private_key
from django import forms
from django.utils import timezone

from accounts.confirm import ConfirmForm
from vault.client import vault

from .models import DeviceAccount

Kind = DeviceAccount.Kind
KEEP = "Để trống thì giữ như cũ."
REASONS = [
    "Cắm dây console tại chỗ",
    "EveSystem không kết nối được thiết bị",
    "Khai báo lại trên thiết bị",
    "Lý do khác",
]


def _password(label, help_text=""):
    widget = forms.PasswordInput(attrs={"autocomplete": "new-password"})
    return forms.CharField(
        label=label, max_length=128, strip=False, required=False, help_text=help_text, widget=widget
    )


class RevealForm(ConfirmForm):
    reason = forms.ChoiceField(label="Lý do xem", choices=[(text, text) for text in REASONS])
    field_order = ("reason", "password", "code", "passkey")


class DeviceAccountForm(forms.ModelForm):
    """Không chuẩn hoá Unicode như biểu mẫu khác vì có ô mật khẩu."""

    password = _password("Mật khẩu trên thiết bị")
    key = forms.CharField(
        label="Khoá riêng SSH",
        max_length=16_000,
        required=False,
        help_text="Dán cả dòng BEGIN, END. Khoá không đặt passphrase vì kho đã mã hoá.",
        widget=forms.Textarea(attrs={"rows": 6, "autocomplete": "off", "spellcheck": "false"}),
    )
    enable = _password(
        "Enable password", "Chỉ Cisco, Ruijie, Aruba cần, khi đăng nhập xong phải gõ enable."
    )

    class Meta:
        model = DeviceAccount
        fields = ["purpose", "username", "kind", "has_enable"]
        widgets = {
            "purpose": forms.RadioSelect,
            "kind": forms.RadioSelect,
            "username": forms.TextInput(
                attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}
            ),
        }
        labels = {"has_enable": "Thiết bị cần enable password"}
        error_messages = {"username": {"required": "Nhập tên đăng nhập trên thiết bị"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["purpose"].choices = DeviceAccount.Purpose.choices
        self.fields["kind"].choices = Kind.choices
        if not self.instance._state.adding:
            # Loại nằm trong đường dẫn của kho, đổi thì phải tạo tài khoản khác.
            self.fields["purpose"].disabled = True
        # Kho mất dữ liệu thì phải nhập lại, không giữ được bản cũ.
        self.stored = set()
        if not self.instance._state.adding and not self.instance.is_lost:
            self.stored = set(self.instance.names)
        for name in self.stored:
            self.fields[name].help_text = KEEP

    def clean_username(self):
        name = self.cleaned_data["username"]
        if not name.isprintable() or any(letter.isspace() for letter in name):
            raise forms.ValidationError("Tên đăng nhập không có dấu cách")
        return name

    def clean_purpose(self):
        purpose = self.cleaned_data["purpose"]
        same = DeviceAccount.objects.filter(device=self.instance.device, purpose=purpose)
        if same.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(
                "Thiết bị này đã có tài khoản loại đó, sửa tài khoản đang có"
            )
        return purpose

    def clean_key(self):
        text = self.cleaned_data["key"].replace("\r\n", "\n").strip()
        if not text:
            return ""
        text += "\n"
        try:
            load_ssh_private_key(text.encode(), None)
        except (ValueError, TypeError, UnsupportedAlgorithm):
            raise forms.ValidationError(
                "Không đọc được khoá. Dùng khoá OpenSSH, không đặt passphrase."
            ) from None
        return text

    def clean(self):
        data = super().clean()
        kind = data.get("kind")
        needed = {Kind.PASSWORD: "Nhập mật khẩu", Kind.KEY: "Dán khoá riêng SSH"}
        # Đã báo sai định dạng thì không báo thiếu thêm lần nữa.
        if kind in needed and kind not in self.stored and not data.get(kind):
            if kind not in self.errors:
                self.add_error(kind, needed[kind])
        if data.get("has_enable") and "enable" not in self.stored and not data.get("enable"):
            self.add_error("enable", "Nhập enable password")
        return data

    def save(self, commit=True):
        """Gọi trong transaction: kho từ chối thì VaultProblem làm cơ sở dữ liệu quay lại như cũ."""
        old = set() if self.instance._state.adding else set(self.initial_names)
        account = super().save(commit=False)
        fresh = {name: self.cleaned_data[name] for name in account.names if self.cleaned_data[name]}
        if fresh:
            account.changed_at, account.is_lost = timezone.now(), False
        account.save()
        for name, value in fresh.items():
            vault().put(account.path(name), value)
        for name in old - set(account.names):
            vault().drop(account.path(name))
        return account

    @property
    def initial_names(self):
        kind, has_enable = self.initial["kind"], self.initial["has_enable"]
        return DeviceAccount(kind=kind, has_enable=has_enable).names
