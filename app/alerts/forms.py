from django import forms

from core.forms import NfcMixin
from inventory.models import Device
from monitor.models import Monitor

from .models import AlertSettings, DeviceThreshold

Metric = DeviceThreshold.Metric


def _check_disk(form, data, low, high):
    warning, critical = data.get(low), data.get(high)
    if warning and critical and warning >= critical:
        form.add_error(high, "Mức Khẩn cấp phải cao hơn mức Cảnh báo")


class SettingsForm(forms.ModelForm):
    class Meta:
        model = AlertSettings
        fields = ["main_seconds", "minor_minutes", "cpu", "ram", "disk_warning", "disk_critical"]

    def clean(self):
        data = super().clean()
        _check_disk(self, data, "disk_warning", "disk_critical")
        return data


class ThresholdForm(NfcMixin, forms.ModelForm):
    # Số liệu nào cần ô nào.
    NEEDS = {
        Metric.LOST: ("seconds",),
        Metric.CPU: ("warning",),
        Metric.RAM: ("warning",),
        Metric.DISK: ("warning", "critical"),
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
        _check_disk(self, data, "warning", "critical")
        return data
