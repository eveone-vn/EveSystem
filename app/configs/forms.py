from django import forms

from accounts.confirm import ConfirmForm
from core.forms import NfcMixin

MAX_MB = 9  # Caddy nhận tối đa 10 MB mỗi lần gửi
REASONS = [
    "Khôi phục thiết bị",
    "Chuyển sang thiết bị mới",
    "Kiểm tra bản sao lưu",
    "Lý do khác",
]


class DownloadForm(ConfirmForm):
    WHOLE, TEXT = "bo", "chu"
    what = forms.ChoiceField(
        label="Tải gì",
        choices=[
            (WHOLE, "Bộ khôi phục: các file của bản này kèm hướng dẫn từng bước, dạng zip"),
            (TEXT, "Chỉ file cấu hình"),
        ],
        initial=WHOLE,
        widget=forms.RadioSelect,
    )
    reason = forms.ChoiceField(label="Lý do tải", choices=[(text, text) for text in REASONS])
    field_order = ("what", "reason", "password", "code", "passkey")


class ConfigUploadForm(NfcMixin, forms.Form):
    file = forms.FileField(
        label="File cấu hình hoặc file backup",
        max_length=150,
        help_text=f"Tối đa {MAX_MB} MB. Ví dụ file .unf của UniFi, .conf của FortiGate, .rsc.",
        error_messages={
            "required": "Chọn một file",
            "empty": "File này rỗng",
            "max_length": "Tên file quá dài",
        },
        widget=forms.FileInput(attrs={"data-max-mb": MAX_MB}),
    )
    note = forms.CharField(label="Ghi chú", max_length=200, required=False)

    def clean_file(self):
        file = self.cleaned_data["file"]
        if file.size > MAX_MB * 1024 * 1024:
            raise forms.ValidationError(f"File lớn hơn {MAX_MB} MB")
        return file


class PinForm(NfcMixin, forms.Form):
    """Nút Ghim, Bỏ ghim trên từng bản."""

    ghim = forms.BooleanField(required=False)
    note = forms.CharField(max_length=200, required=False)
