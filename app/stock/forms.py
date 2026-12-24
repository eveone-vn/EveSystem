from django import forms

from core.forms import NfcMixin
from inventory.models import Device
from work.forms import date_field

from .models import Handover, HandoverLine, Item, Slip

NUMBER = {"required": "Nhập số lượng", "invalid": "Số lượng phải là số nguyên"}


def _device_name(device):
    return f"{device.name}, {device.asset_code}, {device.site.name}"


class ItemForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Item
        fields = ["name", "unit", "min_level", "place", "note", "is_active"]
        widgets = {
            "unit": forms.TextInput(attrs={"placeholder": "Cái, Sợi, Hộp"}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {
            "min_level": "Tồn còn từng này trở xuống thì báo. Ghi 0 nếu không cần báo.",
            "is_active": "Bỏ chọn thì vật tư không còn trong danh sách nhập, xuất.",
        }
        error_messages = {
            "name": {"required": "Nhập tên vật tư"},
            "unit": {"required": "Nhập đơn vị, ví dụ Cái"},
            "min_level": {"required": "Ghi 0 nếu không cần báo", "invalid": NUMBER["invalid"]},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            del self.fields["is_active"]

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Item.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Đã có vật tư này")
        return name


class SlipForm(NfcMixin, forms.ModelForm):
    day = date_field("Ngày")

    class Meta:
        model = Slip
        fields = ["item", "quantity", "day", "reason", "device"]
        error_messages = {
            "item": {"required": "Chọn vật tư", "invalid_choice": "Vật tư này không có"},
            "quantity": NUMBER,
            "reason": {"required": "Ghi lý do"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        items = self.fields["item"]
        items.queryset = Item.objects.filter(is_active=True).with_stock()
        items.empty_label = "Chọn vật tư"
        items.label_from_instance = lambda i: f"{i.name}, còn {i.stock} {i.unit.lower()}"
        self.fields["quantity"].widget.attrs |= {"min": 1, "inputmode": "numeric"}
        if self.instance.kind == Slip.Kind.IN:
            del self.fields["device"]
            hint = "Ví dụ: Mua theo hoá đơn 0012, nhà cung cấp A"
        else:
            devices = self.fields["device"]
            devices.queryset = Device.objects.filter(is_active=True).select_related("site")
            devices.empty_label = "Không gắn thiết bị"
            devices.label_from_instance = _device_name
            hint = "Ví dụ: Thay dây mạng phòng kế toán"
        self.fields["reason"].widget.attrs["placeholder"] = hint


class CountForm(forms.Form):
    counted = forms.IntegerField(
        label="Số đếm được",
        min_value=0,
        max_value=1_000_000,
        error_messages={
            "required": "Nhập số đếm được",
            "invalid": "Số đếm được phải là số nguyên",
            "min_value": "Số đếm được không nhỏ hơn 0",
            "max_value": "Số này lớn quá",
        },
    )


class HandoverForm(NfcMixin, forms.ModelForm):
    day = date_field("Ngày")

    class Meta:
        model = Handover
        fields = ["kind", "day", "person", "person_title", "staff", "reason", "note"]
        labels = {"person": "Người nhận hoặc người trả"}
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}
        help_texts = {
            "kind": "Bàn giao: IT giao cho nhân viên. Thu hồi: nhân viên trả lại IT.",
            "note": "Có in trong biên bản. Không ghi mật khẩu vào đây.",
        }
        error_messages = {
            "person": {"required": "Nhập họ tên người nhận hoặc người trả"},
            "staff": {"required": "Nhập họ tên người phụ trách IT"},
        }


class LineForm(NfcMixin, forms.ModelForm):
    """Thêm một dòng: chọn thiết bị hoặc chọn vật tư kèm số lượng."""

    class Meta:
        model = HandoverLine
        fields = ["device", "item", "quantity", "condition"]
        help_texts = {
            "quantity": "Chỉ dùng cho vật tư. Thiết bị luôn tính từng chiếc.",
            "condition": "Ví dụ: Mới 95%, kèm sạc, túi đựng",
        }
        error_messages = {"quantity": NUMBER}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        added = self.instance.handover.lines
        devices, items = self.fields["device"], self.fields["item"]
        devices.queryset = (
            Device.objects.filter(is_active=True)
            .exclude(pk__in=added.filter(device__isnull=False).values("device"))
            .select_related("site")
        )
        devices.empty_label = "Không chọn"
        devices.label_from_instance = _device_name
        items.queryset = (
            Item.objects.filter(is_active=True)
            .exclude(pk__in=added.filter(item__isnull=False).values("item"))
            .with_stock()
        )
        items.empty_label = "Không chọn"
        items.label_from_instance = lambda i: f"{i.name}, còn {i.stock} {i.unit.lower()}"
        self.fields["quantity"].required = False
        self.fields["quantity"].widget.attrs |= {"min": 1, "inputmode": "numeric"}
        if not items.queryset.exists():
            del self.fields["item"], self.fields["quantity"]
            devices.empty_label = "Chọn thiết bị"

    def clean(self):
        data = super().clean()
        device, item = data.get("device"), data.get("item")
        if self.errors:
            return data
        if bool(device) == bool(item):
            raise forms.ValidationError(
                "Mỗi dòng chỉ chọn một: thiết bị hoặc vật tư"
                if device
                else "Chọn một thiết bị hoặc một loại vật tư"
            )
        line = self.instance
        data["quantity"] = data.get("quantity") or 1
        if device:
            data["quantity"] = 1
        else:
            give = line.handover.kind == Handover.Kind.GIVE
            if give and data["quantity"] > item.stock:
                self.add_error("quantity", f"Chỉ còn {item.stock} {item.unit.lower()}")
        return data

    def save(self, commit=True):
        self.instance.fill()
        return super().save(commit)


class CancelForm(NfcMixin, forms.Form):
    reason = forms.CharField(
        label="Lý do huỷ", max_length=300, error_messages={"required": "Ghi lý do huỷ"}
    )
