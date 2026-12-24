from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_ssh_private_key
from django import forms
from django.utils import timezone

from accounts.confirm import ConfirmForm
from accounts.proof import ProofForm
from core.forms import NfcMixin, nfc
from vault.client import vault
from work.models import Task

from .models import ConnectSettings, DeviceAccount, Session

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
        fields = ["purpose", "username", "kind", "has_enable", "port", "old_crypto"]
        widgets = {
            "purpose": forms.RadioSelect,
            "kind": forms.RadioSelect,
            "username": forms.TextInput(
                attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}
            ),
        }
        labels = {
            "has_enable": "Thiết bị cần enable password",
            "old_crypto": "Cho phép thuật toán mã hoá cũ (SHA-1)",
        }
        help_texts = {
            "old_crypto": "Chỉ bật cho switch, router đời cũ không nâng firmware được. "
            "Mã hoá yếu hơn nên chỉ dùng trong mạng quản trị riêng."
        }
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


class TaskChoice(forms.ModelChoiceField):
    def label_from_instance(self, task):
        return f"{task.title} (hạn {task.due_on:%d/%m/%Y})"


class OpenForm(ProofForm):
    """Lý do mở phiên, kèm MFA hoặc Face ID nếu lần xác minh trước đã quá 15 phút."""

    account = forms.ModelChoiceField(
        label="Tài khoản", queryset=None, empty_label=None, widget=forms.RadioSelect
    )
    reason = forms.ChoiceField(
        label="Lý do", choices=Session.Reason.choices, widget=forms.RadioSelect
    )
    task = TaskChoice(label="Việc", queryset=None, required=False, empty_label="Chọn việc")
    reason_text = forms.CharField(label="Ghi rõ lý do", max_length=200, required=False)
    field_order = ("account", "reason", "task", "reason_text", "code", "passkey")

    def __init__(self, request, device, *, skip_proof, initial):
        accounts = device.accounts.all()
        tasks = Task.objects.kept().filter(closed_at=None)
        tasks = tasks.filter(device=device) | tasks.filter(device=None)
        initial = {"account": accounts[0] if accounts else None} | initial
        super().__init__(request, request.user, initial=initial)
        self.fields["account"].queryset = accounts
        self.fields["account"].label_from_instance = lambda account: (
            f"{account.get_purpose_display()}: {account.username}"
        )
        self.fields["task"].queryset = tasks.order_by("due_on", "id")
        if skip_proof:
            del self.fields["code"], self.fields["passkey"]
            self.passkey_ready = False

    def clean_reason_text(self):
        return nfc(self.cleaned_data["reason_text"])

    def clean(self):
        data = super().clean()
        reason = data.get("reason")
        if reason == Session.Reason.TASK and not data.get("task") and "task" not in self.errors:
            self.add_error("task", "Chọn việc đang xử lý, hoặc chọn lý do khác")
        if reason != Session.Reason.TASK:
            data["task"] = None
        if reason == Session.Reason.OTHER and not data.get("reason_text"):
            self.add_error("reason_text", "Ghi rõ lý do")
        if reason != Session.Reason.OTHER:
            data["reason_text"] = ""
        return data


class NoteForm(NfcMixin, forms.Form):
    text = forms.CharField(max_length=2000, error_messages={"required": "Chưa ghi gì"})


class ConnectSettingsForm(forms.ModelForm):
    class Meta:
        model = ConnectSettings
        fields = ["ask"]
        widgets = {"ask": forms.RadioSelect}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ask"].choices = ConnectSettings.Ask.choices
