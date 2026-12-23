from django import forms

from core.forms import NfcMixin

from .models import Device, Site

MAX_MB = 5


def _same_name(model, name, instance):
    return model.objects.filter(name__iexact=name).exclude(pk=instance.pk).exists()


class SiteForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Site
        fields = ["name", "address", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}
        error_messages = {"name": {"required": "Nhập tên địa điểm"}}

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if _same_name(Site, name, self.instance):
            raise forms.ValidationError("Đã có địa điểm này")
        return name


class DeviceForm(NfcMixin, forms.ModelForm):
    warranty_until = forms.DateField(
        label="Bảo hành tới",
        required=False,
        input_formats=["%Y-%m-%d", "%d/%m/%Y"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"invalid": "Ngày không đúng, dùng dạng ngày/tháng/năm"},
    )

    class Meta:
        model = Device
        fields = [
            "name",
            "kind",
            "site",
            "place",
            "vendor",
            "model",
            "serial",
            "firmware",
            "mgmt_ip",
            "mgmt_url",
            "warranty_until",
            "note",
        ]
        widgets = {
            "note": forms.Textarea(attrs={"rows": 3}),
            "mgmt_ip": forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "10.10.0.1"}),
        }
        help_texts = {
            "mgmt_url": "Để trống thì mở https cùng IP quản trị.",
            "note": "Không ghi mật khẩu vào đây.",
        }
        error_messages = {
            "name": {"required": "Nhập tên thiết bị"},
            "kind": {"required": "Chọn loại thiết bị", "invalid_choice": "Loại này không có"},
            "site": {"required": "Chọn địa điểm", "invalid_choice": "Địa điểm này không có"},
            "mgmt_ip": {"invalid": "Không phải địa chỉ IP. Ví dụ đúng: 10.10.0.1"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [("", "Chọn loại"), *Device.Kind.choices]
        self.fields["site"].empty_label = "Chọn địa điểm"
        for field in self.fields.values():
            limit = getattr(field, "max_length", None)
            if limit:
                field.error_messages["max_length"] = f"Dài quá {limit} ký tự"
                for validator in field.validators:
                    if getattr(validator, "code", "") == "max_length":
                        validator.message = f"Dài quá {limit} ký tự"

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if _same_name(Device, name, self.instance):
            raise forms.ValidationError("Tên này đã có")
        return name


class UploadForm(forms.Form):
    file = forms.FileField(
        label="File Excel (.xlsx)",
        help_text=f"Tối đa {MAX_MB} MB, 1.000 dòng.",
        error_messages={"required": "Chọn một file", "empty": "File này rỗng"},
        widget=forms.FileInput(
            attrs={
                "accept": ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "data-max-mb": MAX_MB,
            }
        ),
    )
