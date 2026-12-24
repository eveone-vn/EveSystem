import ipaddress

from django import forms
from django.db import transaction

from core.forms import NfcMixin
from inventory.models import Device

from .fields import read_network
from .models import IpAddress, Subnet, Vlan


class SubnetForm(NfcMixin, forms.ModelForm):
    network = forms.CharField(
        label="Dải IP",
        max_length=50,
        error_messages={"required": "Nhập dải IP, ví dụ 10.10.0.0/24"},
        widget=forms.TextInput(attrs={"placeholder": "10.10.0.0/24"}),
    )
    vlan_number = forms.IntegerField(
        label="Số VLAN",
        required=False,
        min_value=1,
        max_value=4094,
        help_text="Để trống nếu dải này không gắn VLAN.",
        error_messages={
            "invalid": "Số VLAN phải là số nguyên",
            "min_value": "Số VLAN từ 1 tới 4094",
            "max_value": "Số VLAN từ 1 tới 4094",
        },
    )
    vlan_name = forms.CharField(label="Tên VLAN", required=False, max_length=100)

    class Meta:
        model = Subnet
        fields = ["site", "network", "name", "gateway", "dhcp_from", "dhcp_to", "note"]
        widgets = {
            "note": forms.Textarea(attrs={"rows": 3}),
            **{
                name: forms.TextInput(attrs={"inputmode": "decimal"})
                for name in ("gateway", "dhcp_from", "dhcp_to")
            },
        }
        help_texts = {
            "name": "Ví dụ: Văn phòng, Camera. Để trống thì hiện tên VLAN.",
            "dhcp_from": "Để trống nếu dải này không cấp IP tự động.",
        }
        error_messages = {
            "site": {"required": "Chọn địa điểm", "invalid_choice": "Địa điểm này không có"},
            **{
                name: {"invalid": "Không phải địa chỉ IP"}
                for name in ("gateway", "dhcp_from", "dhcp_to")
            },
        }

    field_order = [
        "site",
        "network",
        "vlan_number",
        "vlan_name",
        "name",
        "gateway",
        "dhcp_from",
        "dhcp_to",
        "note",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["site"].empty_label = "Chọn địa điểm"
        if self.instance.pk:
            self.initial["network"] = str(self.instance.network)
            self.fields["site"].disabled = True
            self.fields["site"].help_text = "Muốn đổi địa điểm thì tạo dải mới ở nơi đó."
            if vlan := self.instance.vlan:
                self.initial |= {"vlan_number": vlan.number, "vlan_name": vlan.name}

    def clean_network(self):
        return read_network(self.cleaned_data["network"])

    def clean(self):
        data = super().clean()
        network, site = data.get("network"), data.get("site")
        if data.get("vlan_name") and not data.get("vlan_number") and not self.errors:
            self.add_error("vlan_number", "Nhập số VLAN cho tên này")
        if network is None:
            return data
        if site:
            others = Subnet.objects.filter(site=site, network__chong=network)
            if other := others.exclude(pk=self.instance.pk).first():
                self.add_error("network", f"Chồng lên dải {other.network}, {other.title}")
                return data
        for name in ("gateway", "dhcp_from", "dhcp_to"):
            if data.get(name) and ipaddress.ip_address(data[name]) not in network:
                self.add_error(name, f"Địa chỉ này nằm ngoài dải {network}")
        first, last = data.get("dhcp_from"), data.get("dhcp_to")
        if bool(first) != bool(last) and not self.errors.keys() & {"dhcp_from", "dhcp_to"}:
            self.add_error("dhcp_to" if first else "dhcp_from", "Nhập đủ hai đầu của dải DHCP")
        elif first and last and ipaddress.ip_address(first) > ipaddress.ip_address(last):
            self.add_error("dhcp_to", "Địa chỉ cuối phải lớn hơn địa chỉ đầu")
        if self.instance.pk and "network" not in self.errors:
            left = [
                row.address
                for row in self.instance.addresses.filter(is_mgmt=False)
                if ipaddress.ip_address(row.address) not in network
            ]
            if left:
                self.add_error("network", f"Còn {len(left)} IP nằm ngoài dải mới, ví dụ {left[0]}")
        return data

    def save(self, commit=True):
        number = self.cleaned_data["vlan_number"]
        with transaction.atomic():
            vlan = None
            if number:
                vlan = Vlan.objects.filter(site=self.instance.site, number=number).first()
                vlan = vlan or Vlan(site=self.instance.site, number=number)
                if vlan.pk is None or self.cleaned_data["vlan_name"]:
                    vlan.name = self.cleaned_data["vlan_name"]
                    vlan.save()
            self.instance.vlan = vlan
            return super().save(commit)


class VlanForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Vlan
        fields = ["site", "number", "name"]
        error_messages = {
            "site": {"required": "Chọn địa điểm", "invalid_choice": "Địa điểm này không có"},
            "number": {"required": "Nhập số VLAN", "invalid": "Số VLAN phải là số nguyên"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["site"].empty_label = "Chọn địa điểm"
        if self.instance.pk and self.instance.subnets.exists():
            self.fields["site"].disabled = True

    def clean(self):
        data = super().clean()
        number = data.get("number")
        if number is not None and data.get("site"):
            same = Vlan.objects.filter(site=data["site"], number=number)
            if other := same.exclude(pk=self.instance.pk).first():
                self.add_error("number", f"Địa điểm này đã có {other}")
        return data


class AddressForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = IpAddress
        fields = ["address", "state", "device", "name", "note"]
        widgets = {"address": forms.TextInput(attrs={"inputmode": "decimal"})}
        help_texts = {"name": "Tên máy hoặc mục đích, khi không chọn thiết bị."}
        error_messages = {
            "address": {"required": "Nhập địa chỉ IP", "invalid": "Không phải địa chỉ IP"},
            "device": {"invalid_choice": "Thiết bị này không có trong danh sách"},
        }

    def __init__(self, *args, subnet, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.subnet = subnet
        devices = Device.objects.filter(site=subnet.site_id, is_active=True)
        if self.instance.device_id:
            devices = devices | Device.objects.filter(pk=self.instance.device_id)
        self.fields["device"].queryset = devices
        self.fields["device"].empty_label = "Không gắn thiết bị"

    def clean_address(self):
        address, subnet = self.cleaned_data["address"], self.instance.subnet
        if not subnet.usable(address):
            raise forms.ValidationError(f"Địa chỉ này không gán được trong dải {subnet}")
        same = IpAddress.objects.filter(subnet=subnet, address=address)
        same = same.exclude(pk=self.instance.pk).select_related("device").first()
        if same:
            owner = same.owner or same.get_state_display().lower()
            raise forms.ValidationError(
                f"IP này đang gắn với {owner}, ghi ngày {same.created_at:%d/%m/%Y}. Chọn IP khác"
            )
        return address

    def clean(self):
        data = super().clean()
        if not (data.get("device") or data.get("name")) and not self.errors:
            self.add_error("name", "Chọn thiết bị hoặc ghi IP này dùng cho việc gì")
        return data
