import re
from urllib.parse import urlsplit

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_ssh_private_key
from django import forms
from django.utils import timezone

from access.catalog import ASK
from accounts.confirm import ConfirmForm
from accounts.proof import ProofForm
from core.forms import NfcMixin, nfc
from inventory.models import Device
from vault.client import vault
from work.models import Task

from .models import ConnectSettings, DeviceAccount, Session

Kind, Platform = DeviceAccount.Kind, DeviceAccount.Platform
Protocol = DeviceAccount.Protocol
FILE_PATH = re.compile(r"/[A-Za-z0-9._*/-]+")
MARK = re.compile(r"[0-9a-f]{64}")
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


def guess_platform(device):
    """Đoán từ hãng ghi trong hồ sơ. Hãng có nhiều dòng máy thì để người dùng chọn."""
    vendor = f"{device.vendor} {device.model}".lower()
    known = {
        "mikrotik": Platform.MIKROTIK,
        "forti": Platform.FORTIGATE,
        "ruijie": Platform.RUIJIE,
        "ubuntu": Platform.LINUX,
        "linux": Platform.LINUX,
        "debian": Platform.LINUX,
        "windows": Platform.WINDOWS,
        "vmware": Platform.ESXI,
        "esxi": Platform.ESXI,
    }
    return next((platform for name, platform in known.items() if name in vendor), "")


def platform_of(device):
    """Loại thiết bị đã khai ở tài khoản tự đọc, chưa khai thì đoán theo hồ sơ."""
    rows = device.accounts.exclude(platform="").order_by("purpose")
    return rows.values_list("platform", flat=True).first() or guess_platform(device)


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
        fields = [
            "purpose",
            "protocol",
            "username",
            "kind",
            "has_enable",
            "port",
            "old_crypto",
            "platform",
            "mark",
            "files",
            "reads_arp",
        ]
        widgets = {
            "files": forms.Textarea(
                attrs={"rows": 4, "autocapitalize": "none", "spellcheck": "false"}
            ),
            "purpose": forms.RadioSelect,
            "protocol": forms.RadioSelect,
            "kind": forms.RadioSelect,
            "username": forms.TextInput(
                attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}
            ),
        }
        labels = {
            "has_enable": "Thiết bị cần enable password",
            "old_crypto": "Cho phép thuật toán mã hoá cũ (SHA-1)",
            "port": "Cổng",
            "platform": "Loại thiết bị",
            "mark": "Vân tay chứng chỉ (SHA-256)",
            "reads_arp": "Đọc bảng ARP mỗi đêm để so với trang IP, VLAN",
        }
        help_texts = {
            "port": "Để trống thì dùng cổng mặc định: SSH 22, Remote Desktop 3389, "
            "WinRM 5986, ESXi 443.",
            "platform": "Chọn loại thì EveSystem tự backup trước, sau mỗi phiên kết nối, "
            "mỗi đêm một lần lúc 02:10.",
            "mark": "Để trống rồi bấm Backup ngay, EveSystem báo vân tay đang thấy để so.",
            "files": "Mỗi dòng một đường dẫn, dùng được dấu *. "
            "Ví dụ: /etc/ssh/sshd_config, /etc/netplan/*.yaml",
            "old_crypto": "Chỉ bật cho switch, router đời cũ không nâng firmware được. "
            "Mã hoá yếu hơn nên chỉ dùng trong mạng quản trị riêng.",
        }
        error_messages = {"username": {"required": "Nhập tên đăng nhập trên thiết bị"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["purpose"].choices = DeviceAccount.Purpose.choices
        self.fields["kind"].choices = Kind.choices
        self.fields["protocol"].choices = [
            pair for pair in Protocol.choices if pair[0] in DeviceAccount.PORTS
        ]
        # Vân tay thường được chép kèm dấu hai chấm, dài hơn 64 ký tự.
        self.fields["mark"].max_length = None
        self.fields["mark"].validators = []
        self.fields["mark"].widget.attrs = {"maxlength": 120, "spellcheck": "false"}
        self.fields["protocol"].required = self.fields["port"].required = False
        if not self.instance._state.adding:
            # Loại nằm trong đường dẫn của kho, đổi thì phải tạo tài khoản khác.
            self.fields["purpose"].disabled = True
        self.fields["platform"].choices = [("", "Không tự backup"), *Platform.choices]
        if self.instance._state.adding:
            device = self.instance.device
            self.initial["port"] = None
            if "windows" in f"{device.vendor} {device.model} {device.firmware}".lower():
                self.initial |= {"purpose": DeviceAccount.Purpose.ADMIN, "protocol": Protocol.RDP}
            self.initial["platform"] = guess_platform(device)
            self.initial["reads_arp"] = device.kind in (Device.Kind.FIREWALL, Device.Kind.ROUTER)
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

    def clean_mark(self):
        mark = re.sub(r"[:\s]", "", self.cleaned_data["mark"]).lower()
        if mark and not MARK.fullmatch(mark):
            raise forms.ValidationError("Vân tay SHA-256 có 64 ký tự, gồm số và chữ từ a tới f")
        return mark

    def clean_files(self):
        lines = self.cleaned_data["files"].split()
        if bad := [line for line in lines if not FILE_PATH.fullmatch(line)]:
            raise forms.ValidationError(
                f"Đường dẫn {bad[0]} phải bắt đầu bằng / và chỉ gồm chữ không dấu, số, . _ - *"
            )
        return "\n".join(lines)

    def _clean_protocol(self, data):
        """Remote Desktop chỉ dùng cho tài khoản Quản trị, đăng nhập bằng mật khẩu."""
        reads = data.get("purpose") in DeviceAccount.AUTOMATIC
        if reads and (port := DeviceAccount.API_PORTS.get(data.get("platform"))):
            data |= {"protocol": Protocol.API, "has_enable": False, "old_crypto": False}
            if data.get("kind") == Kind.KEY:
                self.add_error("kind", "Windows Server, ESXi chỉ đăng nhập bằng mật khẩu")
            if data.get("port") is None and "port" not in self.errors:
                data["port"] = port
            return
        data["mark"] = ""
        self.errors.pop("mark", None)
        if data.get("purpose") != DeviceAccount.Purpose.ADMIN or not data.get("protocol"):
            data["protocol"] = Protocol.SSH
        if data["protocol"] == Protocol.RDP:
            data |= {"has_enable": False, "old_crypto": False}
            if data.get("kind") == Kind.KEY:
                self.add_error("kind", "Remote Desktop chỉ đăng nhập bằng mật khẩu")
        if data.get("port") is None and "port" not in self.errors:
            data["port"] = DeviceAccount.PORTS[data["protocol"]]

    def _clean_reading(self, data):
        """Các ô chỉ có nghĩa với tài khoản Backup, Đọc cấu hình."""
        platform = data.get("platform", "")
        if data.get("purpose") not in DeviceAccount.AUTOMATIC:
            data |= {"platform": "", "mark": "", "files": "", "reads_arp": False}
            self.errors.pop("files", None)
            self.errors.pop("mark", None)
            return
        if data["purpose"] == DeviceAccount.Purpose.BACKUP and not platform:
            if "platform" not in self.errors:
                self.add_error("platform", "Chọn loại thiết bị để EveSystem biết cách backup")
        if platform != Platform.LINUX:
            data["files"] = ""
        elif not data.get("files") and "files" not in self.errors:
            self.add_error("files", "Ghi ít nhất một file cần lưu")
        if not platform or platform in DeviceAccount.API_PORTS:
            data["reads_arp"] = False
        elif data.get("kind") == Kind.ASK:
            self.add_error("kind", "Muốn tự backup thì phải lưu mật khẩu hoặc khoá SSH")

    def clean(self):
        data = super().clean()
        self._clean_protocol(data)
        self._clean_reading(data)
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
    change = forms.ModelChoiceField(
        label="Phiếu thay đổi", queryset=None, required=False, empty_label="Chọn phiếu"
    )
    reason_text = forms.CharField(label="Ghi rõ lý do", max_length=200, required=False)
    emergency = forms.CharField(
        label="Vì sao phải vào ngay khi chưa có backup",
        max_length=300,
        min_length=10,
        error_messages={
            "required": "Ghi lý do mở khẩn cấp",
            "min_length": "Ghi rõ hơn, từ 10 ký tự",
        },
    )
    copy = forms.BooleanField(label="Cần chép, dán trong phiên này, phải xin duyệt", required=False)
    field_order = (
        "account",
        "reason",
        "task",
        "change",
        "reason_text",
        "emergency",
        "copy",
        "code",
        "passkey",
    )

    def __init__(self, request, device, protocol, *, skip_proof, initial, is_emergency=False):
        # Dòng lệnh thì không chặn chép, dán được nên không hỏi.
        asks = protocol != Protocol.SSH and request.access.rights.risk("cf", device.site_id) == ASK
        accounts = device.accounts.filter(protocol=protocol)
        tasks = Task.objects.kept().filter(closed_at=None)
        tasks = tasks.filter(device=device) | tasks.filter(device=None)
        initial = {"account": accounts[0] if accounts else None} | initial
        super().__init__(request, request.user, initial=initial)
        if "account" in self.fields:
            self.fields["account"].queryset = accounts
            self.fields["account"].label_from_instance = lambda account: (
                f"{account.get_purpose_display()}: {account.username}"
            )
        self.fields["task"].queryset = tasks.order_by("due_on", "id")
        self.fields["change"].queryset = device.changes.open()
        if not is_emergency:
            del self.fields["emergency"]
        if not asks:
            del self.fields["copy"]
        if skip_proof:
            del self.fields["code"], self.fields["passkey"]
            self.passkey_ready = False

    def clean_reason_text(self):
        return nfc(self.cleaned_data["reason_text"])

    def clean_emergency(self):
        return nfc(self.cleaned_data["emergency"])

    def clean(self):
        data = super().clean()
        reason = data.get("reason")
        if reason == Session.Reason.TASK and not data.get("task") and "task" not in self.errors:
            self.add_error("task", "Chọn việc đang xử lý, hoặc chọn lý do khác")
        if reason == Session.Reason.CHANGE and not data.get("change"):
            if "change" not in self.errors:
                self.add_error("change", "Chọn phiếu đang làm, chưa có phiếu thì chọn lý do khác")
        if reason != Session.Reason.TASK:
            data["task"] = None
        if reason != Session.Reason.CHANGE:
            data["change"] = None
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


class OpenWebForm(OpenForm):
    """Trang quản trị: người dùng tự đăng nhập trên trang nên không chọn tài khoản."""

    PLAIN = "http"

    way = forms.ChoiceField(
        label="Trang quản trị chạy bằng",
        choices=[("https", "HTTPS"), (PLAIN, "HTTP, không mã hoá")],
        widget=forms.RadioSelect,
    )
    web_port = forms.IntegerField(label="Cổng", min_value=1, max_value=65535)
    account = None
    field_order = ("way", "web_port", *OpenForm.field_order)

    def __init__(self, request, device, *, initial, **named):
        # Lần trước mở bằng cổng nào thì điền sẵn cổng đó, chưa mở lần nào thì theo khai báo.
        if last := device.sessions.filter(kind=Session.Kind.WEB).first():
            way, port = self.PLAIN if last.is_plain else "https", last.web_port
        else:
            url = urlsplit(device.web_url)
            way = url.scheme
            port = url.port or (80 if way == self.PLAIN else 443)
        initial = {"way": way, "web_port": port} | initial
        super().__init__(request, device, Session.Kind.WEB, initial=initial, **named)
