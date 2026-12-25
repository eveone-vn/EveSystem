from datetime import timedelta

from django import forms
from django.utils import timezone

from core.forms import NfcMixin
from inventory.models import Device, Site
from monitor.models import Monitor

from .models import AlertSettings, DeviceThreshold, Maintenance

Metric = DeviceThreshold.Metric


def _check_pair(form, data, low, high):
    warning, critical = data.get(low), data.get(high)
    if warning and critical and warning >= critical:
        form.add_error(high, "Mức Khẩn cấp phải cao hơn mức Cảnh báo")


class SettingsForm(forms.ModelForm):
    class Meta:
        model = AlertSettings
        fields = ["main_seconds", "minor_minutes", "cpu", "ram", "disk_warning", "disk_critical"]
        fields += ["has_flow", "flow_times", "flow_floor"]
        fields += ["ups_load", "dhcp_warning", "dhcp_critical", "ad_locked"]
        fields += ["has_port_full", "port_full", "has_port_errors", "port_errors"]
        fields += ["has_login", "has_guess", "has_edit", "has_source", "has_burst"]

    def clean(self):
        data = super().clean()
        _check_pair(self, data, "disk_warning", "disk_critical")
        _check_pair(self, data, "dhcp_warning", "dhcp_critical")
        return data


class MaintenanceForm(NfcMixin, forms.ModelForm):
    """Ô "Áp dụng cho" gộp địa điểm, thiết bị: s-3 là địa điểm 3, d-8 là thiết bị 8."""

    MAX = timedelta(days=7)
    target = forms.ChoiceField(label="Áp dụng cho", error_messages={"required": "Chọn nơi bảo trì"})

    class Meta:
        model = Maintenance
        fields = ["starts_at", "ends_at", "reason"]
        help_texts = {"reason": "Ví dụ: cập nhật VMware ESXi."}
        error_messages = {"reason": {"required": "Ghi lý do để sau này còn nhớ"}}
        widgets = {
            name: forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
            for name in ("starts_at", "ends_at")
        }

    field_order = ["target", "starts_at", "ends_at", "reason"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sites = {f"s-{row.pk}": row for row in Site.objects.all()}
        watched = Monitor.objects.running().values("device")
        devices = Device.objects.filter(pk__in=watched).select_related("site").order_by("name")
        self.devices = {f"d-{row.pk}": row for row in devices}
        self.fields["target"].choices = [
            ("", "Chọn địa điểm hoặc thiết bị"),
            ("Địa điểm", [(key, f"Cả địa điểm {row}") for key, row in self.sites.items()]),
            ("Thiết bị", [(key, f"{row}, {row.site}") for key, row in self.devices.items()]),
        ]

    def clean(self):
        data = super().clean()
        start, end = data.get("starts_at"), data.get("ends_at")
        if start and end:
            if end <= start:
                self.add_error("ends_at", "Kết thúc phải sau bắt đầu")
            elif end <= timezone.now():
                self.add_error("ends_at", "Giờ này đã qua")
            elif end - start > self.MAX:
                self.add_error("ends_at", "Tối đa 7 ngày. Dài hơn thì ngừng giám sát thiết bị")
        target = data.get("target", "")
        self.instance.site = self.sites.get(target)
        self.instance.device = self.devices.get(target)
        return data


class ThresholdForm(NfcMixin, forms.ModelForm):
    # Số liệu nào cần ô nào.
    NEEDS = {
        Metric.LOST: ("seconds",),
        Metric.CPU: ("warning",),
        Metric.RAM: ("warning",),
        Metric.DISK: ("warning", "critical"),
        Metric.DHCP: ("warning", "critical"),
    }

    class Meta:
        model = DeviceThreshold
        fields = ["device", "metric", "is_muted", "seconds", "warning", "critical", "reason"]
        widgets = {"metric": forms.RadioSelect}
        help_texts = {"reason": "Ví dụ: chạy báo cáo nặng mỗi tối."}
        error_messages = {
            "device": {"required": "Chọn thiết bị"},
            "metric": {"required": "Chọn số liệu"},
            "reason": {"required": "Ghi lý do để sau này còn nhớ"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        watched = Monitor.objects.running().values("device")
        choices = Device.objects.filter(pk__in=watched).order_by("name")
        if self.instance.pk:
            choices = Device.objects.filter(pk=self.instance.device_id)
        self.fields["device"].queryset = choices
        self.fields["device"].empty_label = "Chọn thiết bị"
        self.fields["metric"].choices = Metric.choices

    def clean(self):
        data = super().clean()
        needs = () if data.get("is_muted") else self.NEEDS.get(data.get("metric"), ())
        for name in ("seconds", "warning", "critical"):
            if name not in needs:
                # Ô đang ẩn, giá trị cũ không còn ý nghĩa.
                data[name] = None
                self.errors.pop(name, None)
            elif data.get(name) is None and name not in self.errors:
                self.add_error(name, "Nhập ngưỡng")
        _check_pair(self, data, "warning", "critical")
        return data
