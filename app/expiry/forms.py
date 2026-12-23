from datetime import date

from django import forms
from django.utils import timezone

from core.forms import NfcMixin
from monitor import tls
from work.forms import SAFE_HINT, PlaceMixin, date_field
from work.models import one_year_later

from .models import Expiry


class ExpiryForm(NfcMixin, PlaceMixin, forms.ModelForm):
    expires_on = date_field("Ngày hết hạn")

    class Meta:
        model = Expiry
        fields = ["name", "kind", "site", "ssl_address", "expires_on", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}
        help_texts = {
            "name": "Ví dụ: SSL mail.congty.example",
            "kind": "Ngày bảo hành ghi ở trang thiết bị, tự có trong danh sách.",
            "site": "Chỉ cần khi mục không gắn thiết bị.",
            "ssl_address": (
                "Ví dụ mail.congty.example hoặc 10.0.0.5:8443. EveSystem tự đọc ngày hết hạn, "
                "đổi chứng chỉ thì ngày tự đổi theo."
            ),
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
        self.order_fields(["name", "kind", "ssl_address", "device", "site", "expires_on", "note"])
        self.fields["kind"].choices = [("", "Chọn loại"), *Expiry.Kind.choices]
        self.fields["site"].empty_label = "Toàn công ty"
        self.fields["expires_on"].required = False
        self.fields["expires_on"].help_text = "Chứng chỉ SSL có ghi địa chỉ thì để trống được."
        self.fields["note"].widget.attrs.pop("maxlength", None)

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_ssl_address(self):
        text = self.cleaned_data["ssl_address"]
        return tls.clean_address(text) if text else ""

    def _read_ssl(self, data):
        """Đọc ngay lúc lưu để người dùng biết địa chỉ đúng hay sai."""
        address = data.get("ssl_address")
        if not address or self.errors:
            return
        self.instance.checked_at = timezone.now()
        try:
            data["expires_on"] = tls.expiry_of(address)
            self.instance.check_problem = ""
        except tls.Unreadable as error:
            self.instance.check_problem = str(error)
            if not data.get("expires_on"):
                text = f"{error}. Ghi tay ngày hết hạn thì vẫn lưu được, EveSystem thử đọc lại sau"
                self.add_error("ssl_address", text)

    def clean(self):
        data = super().clean()
        if data.get("kind") != Expiry.Kind.SSL:
            data["ssl_address"] = ""
            self.errors.pop("ssl_address", None)
        self._read_ssl(data)
        # Có địa chỉ thì ngày được đọc từ chứng chỉ, lỗi đã nằm ở ô địa chỉ.
        if not data.get("expires_on") and not {"expires_on", "ssl_address"} & self.errors.keys():
            if not data.get("ssl_address"):
                self.add_error("expires_on", "Chọn ngày")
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
