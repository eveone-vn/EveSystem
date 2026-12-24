from django import forms

from core.forms import NfcMixin


class ReasonForm(NfcMixin, forms.Form):
    reason = forms.CharField(
        label="Lý do thay đổi",
        min_length=5,
        max_length=1000,
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Ví dụ: mở cổng 443 cho máy chủ web"}
        ),
        error_messages={
            "required": "Ghi lý do thay đổi",
            "min_length": "Ghi rõ hơn, ít nhất 5 ký tự",
        },
    )
