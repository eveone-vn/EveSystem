from django import forms
from django.db.models import Q

from core.forms import NfcMixin
from inventory.models import Device
from ipam.models import Vlan

from .checks import can_have_link
from .models import BackupCopy, InternetLine, Link, OpenPolicy, ServerRole, Zone, ZoneRule


def _choose(field, queryset, empty, required=None, label=None):
    field.queryset = queryset
    field.empty_label = empty
    field.error_messages["required"] = required or empty
    field.error_messages["invalid_choice"] = "Mục này không chọn được"
    if label:
        field.label_from_instance = label


def _with_site(device):
    return f"{device.name}, {device.site.name}"


def _squeeze(data, *names):
    for name in names:
        if data.get(name):
            data[name] = " ".join(data[name].split())


class LinkForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Link
        fields = ["a", "a_port", "b", "b_port", "kind", "note"]
        help_texts = {
            "a_port": "Ghi đúng tên trên thiết bị, ví dụ Gi1/0/3, ether2. Để trống nếu chưa biết.",
            "b_port": "Với VPN thì ghi tên đường VPN.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        devices = can_have_link(Device.objects.select_related("site")).order_by(
            "site__name", "name"
        )
        for name, empty in (("a", "Chọn thiết bị"), ("b", "Chọn thiết bị đầu kia")):
            _choose(self.fields[name], devices, empty, label=_with_site)

    def clean(self):
        data = super().clean()
        _squeeze(data, "a_port", "b_port")
        if data.get("a") and data.get("a") == data.get("b"):
            self.add_error("b", "Hai đầu phải là hai thiết bị khác nhau")
        return data

    def save(self, commit=True):
        # Lưu lại nghĩa là người dùng đã xem, đã đúng.
        note = self.instance.note
        self.instance.confirm()
        # Ghi chú người dùng vừa gõ thì giữ, chỉ bỏ câu do gợi ý của AI để lại.
        if "note" in self.changed_data:
            self.instance.note = note
        return super().save(commit)


class InternetForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = InternetLine
        fields = ["device", "port", "name", "speed", "note"]
        help_texts = {
            "port": "Ví dụ wan1, ether1.",
            "speed": "Ví dụ 300 Mbps.",
            "note": "Không ghi mật khẩu PPPoE vào đây.",
        }
        widgets = {"name": forms.TextInput(attrs={"placeholder": "FTTH chính"})}
        error_messages = {"name": {"required": "Nhập tên đường truyền"}}

    def __init__(self, *args, site=None, **kwargs):
        super().__init__(*args, **kwargs)
        devices = can_have_link(Device.objects.select_related("site"))
        if site:
            devices = devices.filter(site=site)
        _choose(
            self.fields["device"],
            devices.order_by("site__name", "name"),
            "Chọn thiết bị",
            label=_with_site,
        )

    def clean(self):
        data = super().clean()
        _squeeze(data, "name", "port", "speed")
        same = InternetLine.objects.filter(
            device=data.get("device"), name__iexact=data.get("name", "")
        )
        if same.exclude(pk=self.instance.pk).exists():
            self.add_error("name", "Thiết bị này đã có đường truyền cùng tên")
        return data


class ServerForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = ServerRole
        fields = ["role", "host", "backup_to"]
        widgets = {"role": forms.TextInput(attrs={"placeholder": "AD DS, DNS"})}
        help_texts = {"backup_to": "NAS hoặc máy chủ đang giữ bản backup của máy này."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        device = self.instance.device
        near = Device.objects.filter(is_active=True, parent=None).exclude(pk=device.pk)
        if device.kind == Device.Kind.VM:
            hosts = near.filter(site=device.site, kind=Device.Kind.SERVER)
            _choose(self.fields["host"], hosts, "Chưa chọn máy chủ")
        else:
            del self.fields["host"]
        stores = near.filter(
            Q(kind__in=(Device.Kind.STORAGE, Device.Kind.SERVER)) | Q(protects__device=device)
        )
        _choose(
            self.fields["backup_to"],
            stores.select_related("site").distinct().order_by("site__name", "name"),
            "Chưa backup",
            label=_with_site,
        )


class CopyForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = BackupCopy
        fields = ["nas", "name", "is_offsite", "note"]
        widgets = {"name": forms.TextInput(attrs={"placeholder": "NAS chi nhánh, ổ USB, đám mây"})}
        help_texts = {
            "is_offsite": "Chọn khi bản này nằm ở toà nhà khác hoặc trên đám mây.",
            "note": "Không ghi tài khoản, mật khẩu vào đây.",
        }
        error_messages = {"name": {"required": "Ghi bản sao nằm ở đâu"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        boxes = Device.objects.filter(
            is_active=True, kind__in=(Device.Kind.STORAGE, Device.Kind.SERVER)
        ).select_related("site")
        _choose(self.fields["nas"], boxes, "Chọn NAS", label=_with_site)

    def clean(self):
        data = super().clean()
        _squeeze(data, "name")
        same = BackupCopy.objects.filter(nas=data.get("nas"), name__iexact=data.get("name", ""))
        if same.exclude(pk=self.instance.pk).exists():
            self.add_error("name", "Bản sao này đã khai")
        return data


class ZoneForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Zone
        fields = ["name", "trust", "text", "vlans"]
        widgets = {
            "vlans": forms.CheckboxSelectMultiple,
            "text": forms.TextInput(attrs={"placeholder": "Web công ty, VPN gateway"}),
        }
        error_messages = {
            "name": {"required": "Nhập tên vùng"},
            "trust": {"required": "Chọn mức tin cậy"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trust"].choices = [("", "Chọn mức tin cậy"), *Zone.Trust.choices]
        vlans = Vlan.objects.filter(site=self.instance.site_id)
        if vlans.exists():
            self.fields["vlans"].queryset = vlans
        else:
            del self.fields["vlans"]

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        same = Zone.objects.filter(site=self.instance.site_id, name__iexact=name)
        if same.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Địa điểm này đã có vùng cùng tên")
        return name


class PairForm(NfcMixin, forms.ModelForm):
    def __init__(self, *args, site=None, **kwargs):
        super().__init__(*args, **kwargs)
        zones = Zone.objects.filter(site=site)
        _choose(self.fields["source"], zones, "Chọn vùng mở kết nối")
        _choose(self.fields["target"], zones, "Chọn vùng nhận kết nối")

    def clean(self):
        data = super().clean()
        if data.get("source") and data.get("source") == data.get("target"):
            self.add_error("target", "Chọn hai vùng khác nhau")
        return data


class RuleForm(PairForm):
    is_allowed = forms.TypedChoiceField(
        label="Quy định",
        choices=[("1", "Cho phép"), ("0", "Chặn")],
        coerce=lambda value: value == "1",
    )

    class Meta:
        model = ZoneRule
        fields = ["source", "target", "is_allowed", "services"]
        widgets = {"services": forms.TextInput(attrs={"placeholder": "443, 445, RDP"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["is_allowed"] = "1" if self.instance.is_allowed else "0"

    def clean(self):
        data = super().clean()
        same = ZoneRule.objects.filter(source=data.get("source"), target=data.get("target"))
        if same.exclude(pk=self.instance.pk).exists():
            self.add_error("target", "Chiều này đã có quy định, sửa quy định đó")
        return data


class PolicyForm(PairForm):
    class Meta:
        model = OpenPolicy
        fields = ["name", "source", "target", "services", "reason"]
        help_texts = {"name": "Ghi đúng tên trên tường lửa."}
        error_messages = {"name": {"required": "Nhập tên policy"}}
