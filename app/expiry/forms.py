from datetime import date

from django import forms
from django.utils import timezone

from core.forms import NfcMixin
from work.forms import SAFE_HINT, PlaceMixin, date_field
from work.models import one_year_later

from .models import Expiry


class ExpiryForm(NfcMixin, PlaceMixin, forms.ModelForm):
    expires_on = date_field("Ngày hết hạn")

    class Meta:
        model = Expiry
        fields = ["name", "kind", "site", "expires_on", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}
        help_texts = {
            "name": "Ví dụ: SSL mail.congty.example",
            "kind": "Ngày bảo hành ghi ở trang thiết bị, tự có trong danh sách.",
            "site": "Chỉ cần khi mục không gắn thiết bị.",
            "note": f"Ví dụ nhà cung cấp, số hợp đồng. {SAFE_HINT}",
        }
        error_messages = {
            "name": {"required": "Nhập tên mục", "max_length": "Dài quá 150 ký tự"},
            "kind": {"required": "Chọn loại"},
            "note": {"max_length": "Dài quá 2.000 ký tự"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setup_place()
        self.order_fields(["name", "kind", "device", "site", "expires_on", "note"])
        self.fields["kind"].choices = [("", "Chọn loại"), *Expiry.Kind.choices]
        self.fields["site"].empty_label = "Toàn công ty"
        self.fields["note"].widget.attrs.pop("maxlength", None)

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean(self):
        data = super().clean()
        if self.instance.device:
            data["site"] = None
        return data


class RenewForm(forms.Form):
    day = date_field("Hết hạn mới")

    def __init__(self, *args, current, **kwargs):
        super().__init__(*args, **kwargs)
        self.current = current
        suggested = one_year_later(current)
        if suggested > current and suggested >= timezone.localdate():
            self.initial["day"] = suggested
            self.fields["day"].help_text = "Đang gợi ý thêm 1 năm, sửa lại cho đúng giấy tờ."

    def clean_day(self):
        day = self.cleaned_data["day"]
        if self.current == date.max:
            raise forms.ValidationError(
                "Mục này ghi không hết hạn. Muốn đổi thì sửa ở trang của mục"
            )
        if day <= self.current:
            raise forms.ValidationError(f"Chọn ngày sau {self.current:%d/%m/%Y}")
        if day < timezone.localdate():
            raise forms.ValidationError("Ngày này đã qua, kiểm tra lại năm")
        return day
