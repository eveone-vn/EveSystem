from django import forms
from django.utils import timezone

from core.forms import NfcMixin
from work.forms import SAFE_HINT, date_field

from .criteria import CRITERIA, GROUPS, num
from .facts import FACTORS
from .models import LifeEnd, Need, Statement


class NeedForm(forms.ModelForm):
    class Meta:
        model = Need
        fields = [
            "people",
            "growth",
            "wired",
            "cameras",
            "aps",
            "internet",
            "ram",
            "storage",
            "watts",
            "pause",
            "rank",
        ]
        help_texts = {
            "wired": "Máy tính, điện thoại IP, máy in, không tính camera, AP.",
            "internet": "Cộng tốc độ mọi đường Internet đang thuê.",
            "ram": "Cộng RAM đã cấp cho mọi máy ảo.",
            "storage": "Để trống thì cộng ổ của các máy chủ đang giám sát.",
            "watts": "Xem trên màn hình UPS, iDRAC, hoặc cộng công suất của các máy trong tủ.",
            "rank": "Doanh nghiệp vừa, nhỏ thường chọn cấp độ 2.",
        }


class StatementForm(NfcMixin, forms.ModelForm):
    is_good = forms.TypedChoiceField(
        label="Kết quả",
        choices=[("1", "Đạt"), ("0", "Chưa đạt")],
        coerce=lambda value: value == "1",
        widget=forms.RadioSelect,
        error_messages={"required": "Chọn Đạt hoặc Chưa đạt"},
    )
    on = date_field("Ngày kiểm tra")

    class Meta:
        model = Statement
        fields = ["is_good", "text", "on"]
        help_texts = {"text": f"Ghi đã kiểm tra gì, ở đâu. {SAFE_HINT}"}
        error_messages = {"text": {"required": "Ghi bằng chứng để sau này kiểm tra lại được"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["is_good"] = "1" if self.instance.is_good else "0"
        else:
            self.initial.setdefault("on", timezone.localdate())

    def clean_on(self):
        on = self.cleaned_data["on"]
        if on > timezone.localdate():
            raise forms.ValidationError("Ngày kiểm tra không được ở tương lai")
        return on


class LifeEndForm(NfcMixin, forms.ModelForm):
    ends_on = date_field("Hết hỗ trợ ngày")

    class Meta:
        model = LifeEnd
        fields = ["vendor", "model", "ends_on", "source", "note"]
        help_texts = {
            "model": "Ghi phần tên riêng của dòng máy, ví dụ FortiGate 60E, 2960-X. "
            "Các bản cùng dòng tự khớp.",
            "source": "Link trang của hãng ghi ngày này.",
        }


class RulesForm(forms.Form):
    """Tỉ trọng từng nhóm, hệ số trong công thức, tiêu chí nào đang dùng."""

    def __init__(self, data=None, *, book):
        super().__init__(data)
        self.book = book
        for key, name, weight, _ in GROUPS:
            self.fields[f"nhom-{key}"] = forms.IntegerField(
                label=name, min_value=0, max_value=100, initial=book.weights.get(key, weight)
            )
        for key, (value, low, high, name) in FACTORS.items():
            self.fields[f"so-{key}"] = forms.FloatField(
                label=name,
                min_value=low,
                max_value=high,
                initial=book.factors.get(key, value),
                help_text=f"Mặc định {num(value, 2)}, từ {num(low, 2)} tới {num(high, 2)}.",
            )
        for row in CRITERIA:
            self.fields[f"dung-{row.key}"] = forms.BooleanField(
                label=row.title, required=False, initial=row.key not in book.off
            )

    def _some(self, start):
        return [field for field in self if field.name.startswith(start)]

    def group_fields(self):
        return self._some("nhom-")

    def factor_fields(self):
        return self._some("so-")

    def criterion_fields(self):
        """[(tên nhóm, [(ô chọn, tiêu chí)])]."""
        return [
            (name, [(self[f"dung-{row.key}"], row) for row in CRITERIA if row.group == key])
            for key, name, *_ in GROUPS
        ]

    def clean(self):
        data = super().clean()
        weights = [data.get(f"nhom-{key}") for key, *_ in GROUPS]
        if None not in weights and not sum(weights):
            raise forms.ValidationError("Cần ít nhất một nhóm có tỉ trọng lớn hơn 0")
        if not any(data.get(f"dung-{row.key}") for row in CRITERIA):
            raise forms.ValidationError("Cần giữ ít nhất một tiêu chí")
        return data

    def save(self):
        """Chỉ lưu chỗ khác mặc định, để bản sau đổi mặc định thì tự theo."""
        data, book = self.cleaned_data, self.book
        book.weights = {
            key: data[f"nhom-{key}"]
            for key, _, weight, _ in GROUPS
            if data[f"nhom-{key}"] != weight
        }
        book.factors = {
            key: data[f"so-{key}"] for key, row in FACTORS.items() if data[f"so-{key}"] != row[0]
        }
        book.off = [row.key for row in CRITERIA if not data[f"dung-{row.key}"]]
        book.save()
