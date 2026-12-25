from django import forms

from alerts.models import DeviceThreshold
from alerts.thresholds import Thresholds, set_lost
from core.forms import NfcMixin

from .models import Monitor, SnmpAccount
from .profiles import WITH_AGENT, Profile, guess

Version = SnmpAccount.Version
LEAST_LOST, MOST_LOST = 60, 3600
KEEP = "Để trống thì giữ mật khẩu đang dùng."


def _password(label, help_text=""):
    return forms.CharField(
        label=label,
        required=False,
        strip=False,
        max_length=128,
        help_text=help_text,
        widget=forms.PasswordInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
    )


class SnmpAccountForm(forms.ModelForm):
    """Không chuẩn hoá Unicode như biểu mẫu khác vì có ô mật khẩu."""

    auth = _password("Authentication password", "Từ 8 ký tự.")
    priv = _password("Privacy password", "Từ 8 ký tự, nên khác authentication password.")
    community = _password("Community")

    class Meta:
        model = SnmpAccount
        fields = ["name", "version", "username", "auth_protocol", "priv_protocol"]
        widgets = {
            "version": forms.RadioSelect,
            "username": forms.TextInput(
                attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}
            ),
        }
        help_texts = {"name": "Ví dụ SNMP-MANG. Tên này hiện khi khai báo thiết bị."}
        error_messages = {"name": {"required": "Đặt tên cho bộ mật khẩu"}}

    field_order = [
        "name",
        "version",
        "username",
        "auth_protocol",
        "auth",
        "priv_protocol",
        "priv",
        "community",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["version"].choices = Version.choices
        # Dữ liệu cũ của bộ khác phiên bản, hoặc không giải mã được, thì phải nhập lại.
        self.stored = set()
        if not self.instance._state.adding and not self.instance.is_broken:
            self.stored = {name for name in SnmpAccount.SECRETS if self.instance.has(name)}
        for name in self.stored:
            self.fields[name].help_text = KEEP

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        same = SnmpAccount.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if same.exists():
            raise forms.ValidationError("Tên này đã có")
        return name

    def clean_version(self):
        version = self.cleaned_data["version"]
        used = not self.instance._state.adding and self.instance.monitors.exists()
        if used and version != self.instance.version:
            raise forms.ValidationError(
                "Bộ này đang dùng cho thiết bị nên không đổi phiên bản được. Tạo bộ mới."
            )
        return version

    def clean(self):
        data = super().clean()
        if data.get("version") == Version.V3:
            if not data.get("username"):
                self.add_error("username", "Nhập tên người dùng SNMP trên thiết bị")
            for name in ("auth", "priv"):
                value = data.get(name, "")
                if not value and name not in self.stored:
                    self.add_error(name, "Nhập mật khẩu")
                elif value and len(value) < 8:
                    self.add_error(name, "SNMPv3 bắt buộc từ 8 ký tự")
        elif data.get("version") == Version.V2:
            if not data.get("community") and "community" not in self.stored:
                self.add_error("community", "Nhập community")
        return data

    def save(self, commit=True):
        account = super().save(commit=False)
        if not account.is_v3:
            account.username = ""
        for name in SnmpAccount.SECRETS:
            if name not in account.names:
                if account.has(name):
                    account.set_secret(name, "")
            elif self.cleaned_data[name]:
                account.set_secret(name, self.cleaned_data[name])
        if commit:
            account.save()
        return account


METHOD_HELP = {
    Monitor.Method.AGENT: "Khuyến nghị cho Windows Server, Linux. Đọc đủ số liệu, có mã hoá",
    Monitor.Method.SNMP3: "Khuyến nghị. Mật khẩu, số liệu được mã hoá trên đường truyền",
    Monitor.Method.SNMP2: "Chỉ dùng cho thiết bị cũ, mật khẩu đi trên mạng không mã hoá",
    Monitor.Method.PING: "Không cần mật khẩu, chỉ biết còn kết nối hay không",
}
VERSIONS = {Monitor.Method.SNMP3: Version.V3, Monitor.Method.SNMP2: Version.V2}


class AccountChoice(forms.ModelChoiceField):
    def __init__(self, label, **options):
        defaults = {
            "queryset": SnmpAccount.objects.all(),
            "empty_label": "Chọn bộ mật khẩu",
            "help_text": "Dùng chung cho nhiều thiết bị. Mật khẩu không hiện ở đây.",
        }
        super().__init__(
            **(defaults | options),
            label=label,
            required=False,
            error_messages={"invalid_choice": "Bộ mật khẩu này không còn"},
        )


class MonitorForm(NfcMixin, forms.ModelForm):
    account3 = AccountChoice(
        "Bộ mật khẩu SNMPv3", queryset=SnmpAccount.objects.filter(version=Version.V3)
    )
    account2 = AccountChoice(
        "Bộ mật khẩu SNMP v2c", queryset=SnmpAccount.objects.filter(version=Version.V2)
    )
    spare = AccountChoice(
        "SNMP dự phòng, không bắt buộc",
        empty_label="Không dùng",
        help_text="Agent ngừng gửi thì EveSystem đọc tạm qua SNMP.",
    )
    lost_after = forms.IntegerField(
        label="Báo mất kết nối sau (giây)",
        required=False,
        min_value=LEAST_LOST,
        max_value=MOST_LOST,
        error_messages={
            "min_value": f"Ít nhất {LEAST_LOST} giây",
            "max_value": f"Nhiều nhất {MOST_LOST} giây",
            "invalid": "Nhập số giây",
        },
    )

    class Meta:
        model = Monitor
        fields = ["profile", "method", "is_gateway", "ping_every", "pace"]
        labels = {"profile": "Loại thiết bị"}
        help_texts = {
            "profile": "Quyết định EveSystem đọc số liệu nào.",
            "ping_every": "Tự động: 10 giây cho tường lửa, router, máy chủ, switch chính;"
            " 30 giây cho thiết bị khác.",
            "pace": "Thiết bị cũ hay chập chờn thì chọn Kiên nhẫn: chờ lâu hơn, thử lại nhiều hơn.",
        }
        widgets = {"method": forms.RadioSelect}

    def __init__(self, *args, account=None, picks=True, **kwargs):
        """picks=False: người này không được gán bộ mật khẩu nào khác bộ đang dùng, để không gửi
        được mật khẩu SNMP tới một địa chỉ tuỳ ý.
        """
        super().__init__(*args, **kwargs)
        if not picks:
            account = None
            for name in ("account3", "account2", "spare"):
                field = self.fields[name]
                field.queryset = field.queryset.filter(pk=self.instance.account_id)
                field.help_text = "Chỉ người được gán mật khẩu SNMP mới đổi được bộ khác."
        self.fields["method"].choices = Monitor.Method.choices
        for name in ("ping_every", "pace"):
            # Trang mở từ trước lúc cập nhật chưa có hai ô này thì giữ mức đang dùng.
            self.fields[name].required = False
        if self.instance._state.adding:
            profile = guess(self.instance.device)
            self.initial["profile"] = profile
            self.initial["method"] = (
                Monitor.Method.AGENT if profile in WITH_AGENT else Monitor.Method.SNMP3
            )
        if account:
            self.initial["method"] = Monitor.Method.SNMP3 if account.is_v3 else Monitor.Method.SNMP2
        account = account or self.instance.account
        if account:
            self.initial["account3" if account.is_v3 else "account2"] = account.pk
            self.initial["spare"] = account.pk
        self._start_lost()

    def _start_lost(self):
        device, field = self.instance.device, self.fields["lost_after"]
        usual = Thresholds().usual_lost(self.instance)[0]
        field.widget.attrs["placeholder"] = str(usual)
        field.help_text = f"Để trống thì dùng mức mặc định, {usual} giây."
        own = DeviceThreshold.objects.filter(
            device=device, metric=DeviceThreshold.Metric.LOST
        ).first()
        if own and own.is_muted:
            field.disabled = True
            field.help_text = "Đang tắt báo mất kết nối ở Cài đặt, Ngưỡng cảnh báo."
        elif own:
            self.initial["lost_after"] = own.seconds

    @property
    def methods(self):
        return [(radio, METHOD_HELP[radio.data["value"]]) for radio in self["method"]]

    def clean(self):
        data = super().clean()
        method = data.get("method")
        version = VERSIONS.get(method)
        data["account"] = None
        if method == Monitor.Method.AGENT:
            data["account"] = data.get("spare")
            if data.get("profile") in Profile.values and data["profile"] not in WITH_AGENT:
                self.add_error("method", "Agent chỉ dùng cho Windows Server, Linux. Chọn SNMPv3")
        elif version:
            name = f"account{version}"
            data["account"] = data.get(name)
            if not data["account"] and name not in self.errors:
                self.add_error(name, "Chọn bộ mật khẩu")
        return data

    def clean_is_gateway(self):
        wanted = self.cleaned_data["is_gateway"]
        site = self.instance.device.site
        other = Monitor.objects.filter(is_gateway=True, device__site=site).exclude(
            pk=self.instance.pk
        )
        if wanted and (found := other.select_related("device").first()):
            raise forms.ValidationError(
                f"{site} đã có thiết bị cửa ngõ là {found.device}. Bỏ chọn ở thiết bị đó trước."
            )
        return wanted

    def save(self, commit=True):
        self.instance.account = self.cleaned_data["account"]
        self.instance.is_on = True
        if "lost_after" in self.changed_data:
            seconds = self.cleaned_data["lost_after"]
            set_lost(self.instance.device, seconds, "Đặt ở trang khai báo giám sát")
        return super().save(commit)


class AgentForm(forms.Form):
    eve_ip = forms.GenericIPAddressField(
        label="IP của EveSystem",
        help_text="Tường lửa trên máy chủ chỉ mở cổng của agent cho IP này.",
        error_messages={"required": "Nhập IP của EveSystem", "invalid": "IP chưa đúng"},
    )
