from django import forms
from django.utils.choices import CallableChoiceIterator

from accounts.roles import allows
from core.forms import NfcMixin
from core.sheets import MAX_MB
from ipam.rules import owner_of

from .labels import CUSTOM, MAX_SIDE, MIN_SIDE, SIZES, parse_size
from .models import CODE_HELP, Device, Rack, Site


def _same_name(model, name, instance):
    return model.objects.filter(name__iexact=name).exclude(pk=instance.pk).exists()


class SiteForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Site
        fields = ["name", "code", "address", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}
        error_messages = {"name": {"required": "Nhập tên địa điểm"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Gõ chữ thường cũng nhận, clean_code đổi sang chữ hoa.
        self.fields["code"] = forms.RegexField(
            r"^[A-Za-z0-9]{2,6}$",
            label="Mã ngắn",
            required=False,
            max_length=6,
            help_text=f"{CODE_HELP}. Bỏ trống thì EveSystem tự đặt.",
            error_messages={"invalid": CODE_HELP},
        )

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if _same_name(Site, name, self.instance):
            raise forms.ValidationError("Đã có địa điểm này")
        return name

    def clean_code(self):
        code = self.cleaned_data["code"].upper()
        same = Site.objects.filter(code=code).exclude(pk=self.instance.pk).first() if code else None
        if same:
            raise forms.ValidationError(f"Mã này đang dùng cho {same}")
        return code


class RackForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Rack
        fields = ["name", "site", "room", "units", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}
        help_texts = {"units": "Tủ thông dụng: 42, 27, 20, 15, 10, 6. U1 ở dưới cùng."}
        error_messages = {
            "name": {"required": "Nhập tên tủ"},
            "site": {"required": "Chọn địa điểm", "invalid_choice": "Địa điểm này không có"},
            "units": {"required": "Nhập số U của tủ", "invalid": "Số U phải là số nguyên"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["site"].empty_label = "Chọn địa điểm"
        if self.instance.pk and self.instance.devices.exists():
            self.fields["site"].disabled = True
            self.fields["site"].help_text = "Tủ đang có thiết bị nên không đổi được địa điểm."

    def clean_units(self):
        units = self.cleaned_data["units"]
        if self.instance.pk:
            for device in self.instance.devices.filter(is_active=True, rack_unit__isnull=False):
                if device.top_unit > units:
                    raise forms.ValidationError(f"{device} đang nằm ở {device.units_text}")
        return units

    def clean(self):
        data = super().clean()
        name = " ".join(data.get("name", "").split())
        if name and data.get("site"):
            data["name"] = name
            same = Rack.objects.filter(site=data["site"], name__iexact=name)
            if same.exclude(pk=self.instance.pk).exists():
                self.add_error("name", "Địa điểm này đã có tủ cùng tên")
        return data


def rack_choices():
    """Tủ gom theo địa điểm để chọn không nhầm nơi."""
    groups = {}
    for rack in Rack.objects.select_related("site"):
        room = f", {rack.room}" if rack.room else ""
        groups.setdefault(rack.site.name, []).append((rack.pk, f"{rack.name}{room}"))
    return [("", "Không nằm trong tủ"), *groups.items()]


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
            "asset_code",
            "kind",
            "site",
            "rack",
            "place",
            "rack_unit",
            "rack_height",
            "holder",
            "importance",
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
            "asset_code": "Để trống thì EveSystem tự đặt, ví dụ TB-0042.",
            "rack_unit": "Vạch U dưới cùng mà thiết bị chiếm. Để trống nếu chưa xếp chỗ.",
            "place": "Ghi khi không nằm trong tủ, ví dụ Trần tầng 1.",
            "importance": "Quan trọng: mất kết nối là Khẩn cấp, gửi tin cả ngoài giờ.",
            "holder": "Người hoặc bộ phận chịu trách nhiệm.",
            "mgmt_url": "Để trống thì mở https cùng IP quản trị.",
            "note": "Không ghi mật khẩu vào đây.",
        }
        error_messages = {
            "name": {"required": "Nhập tên thiết bị"},
            "kind": {"required": "Chọn loại thiết bị", "invalid_choice": "Loại này không có"},
            "site": {"required": "Chọn địa điểm", "invalid_choice": "Địa điểm này không có"},
            "rack": {"invalid_choice": "Tủ này không có"},
            "rack_unit": {"invalid": "Vị trí U phải là số nguyên"},
            "rack_height": {"invalid": "Số U chiếm phải là số nguyên"},
            "mgmt_ip": {"invalid": "Không phải địa chỉ IP. Ví dụ đúng: 10.10.0.1"},
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["kind"].choices = [("", "Chọn loại"), *Device.Kind.choices]
        self.fields["importance"].choices = [
            ("", "Tự chọn theo loại thiết bị"),
            *Device.Importance.choices,
        ]
        self.fields["site"].empty_label = "Chọn địa điểm"
        self.fields["rack"].widget.choices = CallableChoiceIterator(rack_choices)
        self.fields["rack_height"].required = False
        if self.instance.parent_id:
            # Module luôn ở cùng chỗ với thiết bị chính.
            for name in ("site", "rack", "rack_unit", "rack_height", "place"):
                del self.fields[name]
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

    def clean_asset_code(self):
        # Xoá trắng mã đang có thì giữ mã cũ, tem đã dán vẫn đúng.
        code = "".join(self.cleaned_data["asset_code"].split()).upper()
        code = code or self.instance.asset_code
        if not code:
            return code
        same = Device.objects.filter(asset_code__iexact=code).exclude(pk=self.instance.pk).first()
        if same:
            raise forms.ValidationError(f"Mã này đang dùng cho {same}")
        return code

    def clean_mgmt_ip(self):
        address, device = self.cleaned_data["mgmt_ip"], self.instance
        is_admin = self.user and allows(self.user, "kn", 4)
        if device.pk and "mgmt_ip" in self.changed_data and not is_admin and device.has_logins:
            raise forms.ValidationError(
                "EveSystem giữ mật khẩu của thiết bị này. Đổi IP cần toàn quyền ở Kết nối thiết bị"
            )
        return address

    def clean_rack_height(self):
        return self.cleaned_data["rack_height"] or 1

    def clean(self):
        data = super().clean()
        site = self.instance.site if self.instance.parent_id else data.get("site")
        if data.get("mgmt_ip") and site and self.instance.is_active:
            owner = owner_of(site.pk, data["mgmt_ip"], self.instance.pk)
            if owner:
                self.add_error("mgmt_ip", f"IP này đang gắn với {owner}. Chọn IP khác")
        rack, unit = data.get("rack"), data.get("rack_unit")
        if "rack" not in self.fields or self.errors.keys() & {"rack", "rack_unit", "rack_height"}:
            return data
        if rack and data.get("kind") == Device.Kind.VM:
            self.add_error("rack", "Máy ảo không nằm trong tủ, bỏ chọn tủ rack")
            return data
        if rack is None:
            if unit:
                self.add_error("rack", "Chọn tủ rack hoặc bỏ trống vị trí U")
            return data
        if data.get("site") and rack.site_id != data["site"].pk:
            self.add_error("rack", f"Tủ này ở {rack.site}, thiết bị ở {data['site']}")
            return data
        if unit:
            spot = Device(
                pk=self.instance.pk, rack=rack, rack_unit=unit, rack_height=data["rack_height"]
            )
            if spot.top_unit > rack.units:
                self.add_error("rack_unit", f"{rack} chỉ có {rack.units}U")
            elif self.instance.is_active and (taken := spot.unit_clashes().first()):
                self.add_error("rack_unit", f"{taken} đang nằm ở {taken.units_text}")
        return data


class ModuleForm(NfcMixin, forms.Form):
    """Gắn module có sẵn vào một thiết bị chính, hoặc chuyển module sang thiết bị khác."""

    note = forms.CharField(label="Ghi chú", required=False, max_length=255)

    def __init__(self, *args, module=None, parent=None, **kwargs):
        super().__init__(*args, **kwargs)
        free = Device.objects.filter(is_active=True).select_related("site")
        if module is None:
            # Thiết bị đang mang module khác thì không gắn tiếp vào thiết bị nữa.
            name, label = "module", "Module"
            free = free.filter(modules__isnull=True).exclude(pk=parent.pk)
            free = free.exclude(parent=parent)
            missing = "Chọn module"
        else:
            name, label = "parent", "Gắn vào"
            free = free.filter(parent__isnull=True).exclude(pk__in=[module.pk, module.parent_id])
            missing = "Chọn thiết bị chính"
        self.fields[name] = forms.ModelChoiceField(
            label=label,
            queryset=free.distinct(),
            empty_label=missing,
            error_messages={"required": missing, "invalid_choice": "Thiết bị này không chọn được"},
        )
        self.fields[name].label_from_instance = self._name
        self.order_fields([name, "note"])

    @staticmethod
    def _name(device):
        where = f"đang gắn vào {device.parent}" if device.parent_id else device.site.name
        return f"{device.name}, {device.asset_code}, {where}"


class LabelForm(forms.Form):
    size = forms.ChoiceField(
        label="Khổ nhãn",
        choices=[*((f"{w}x{h}", f"{w} x {h} mm") for w, h in SIZES), (CUSTOM, "Khổ khác")],
    )
    width = forms.IntegerField(
        label="Rộng (mm)", required=False, min_value=MIN_SIDE, max_value=MAX_SIDE
    )
    height = forms.IntegerField(
        label="Cao (mm)", required=False, min_value=MIN_SIDE, max_value=MAX_SIDE
    )
    copies = forms.IntegerField(
        label="Số bản mỗi thiết bị",
        initial=1,
        min_value=1,
        max_value=20,
        error_messages={"required": "Nhập số bản", "invalid": "Số bản phải là số nguyên"},
    )

    def __init__(self, *args, size=None, **kwargs):
        super().__init__(*args, **kwargs)
        if size in SIZES:
            self.initial["size"] = f"{size[0]}x{size[1]}"
        elif size:
            self.initial |= {"size": CUSTOM, "width": size[0], "height": size[1]}

    def clean(self):
        data = super().clean()
        if data.get("size") == CUSTOM:
            for name in ("width", "height"):
                if name not in self.errors and not data.get(name):
                    self.add_error(name, "Nhập khổ nhãn")
            data["mm"] = data.get("width"), data.get("height")
        elif data.get("size"):
            data["mm"] = parse_size(data["size"])
        return data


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
