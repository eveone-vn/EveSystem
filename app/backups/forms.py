from django import forms

from core.forms import NfcMixin
from inventory.models import Device

from .models import BackupJob, BackupSource


class SourceForm(forms.ModelForm):
    class Meta:
        model = BackupSource
        fields = ["device", "address"]
        help_texts = {
            "device": "Chưa thấy NAS thì thêm thiết bị loại Lưu trữ, ghi IP quản trị trước.",
            "address": "Chỉ ghi khi NAS gửi tin bằng IP khác IP quản trị.",
        }
        error_messages = {
            "device": {"required": "Chọn NAS"},
            "address": {"invalid": "Nhập đúng dạng IP, ví dụ 192.168.10.20"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        device = self.fields["device"]
        device.queryset = Device.objects.filter(
            is_active=True, kind=Device.Kind.STORAGE, mgmt_ip__isnull=False
        ).select_related("site")
        device.empty_label = "Chọn NAS"
        if self.instance.pk:
            # Đổi sang NAS khác thì lịch sử job lẫn lộn, thêm nguồn mới sẽ rõ hơn.
            del self.fields["device"]


class JobForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = BackupJob
        fields = ["max_hours", "is_watched"]
        help_texts = {
            "max_hours": "Job chạy hằng đêm để 26 giờ, hằng tuần để 170 giờ.",
            "is_watched": "Tắt khi đã xoá job trên NAS hoặc không cần báo.",
        }
        error_messages = {
            "max_hours": {
                "required": "Nhập số giờ",
                "invalid": "Nhập số giờ, ví dụ 26",
                "min_value": "Nhập từ 2 tới 800",
                "max_value": "Nhập từ 2 tới 800",
            }
        }
