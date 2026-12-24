import ipaddress
from datetime import timedelta

from django import forms
from django.utils import timezone

from brain.models import Document
from core.forms import NfcMixin
from scans.models import Greenbone
from work.forms import date_field

from .models import Depth, ScanExclusion, ScanRange
from .scope import BadNetwork, parse

LONGEST = timedelta(days=366)
DAYS = [
    (0, "Thứ Hai"),
    (1, "Thứ Ba"),
    (2, "Thứ Tư"),
    (3, "Thứ Năm"),
    (4, "Thứ Sáu"),
    (5, "Thứ Bảy"),
    (6, "Chủ nhật"),
]


def _reason_field(label, help_text=""):
    return forms.CharField(
        label=label,
        max_length=300,
        help_text=help_text,
        error_messages={"required": "Ghi lý do", "max_length": "Dài quá 300 ký tự"},
    )


def _ahead(day, longest=LONGEST):
    today = timezone.localdate()
    if day <= today:
        raise forms.ValidationError("Chọn một ngày sau hôm nay")
    if day > today + longest:
        raise forms.ValidationError("Xa nhất là một năm")
    return day


class DueForm(forms.Form):
    due_on = date_field("Hạn xử lý")


class AcceptForm(NfcMixin, forms.Form):
    reason = _reason_field("Lý do chấp nhận rủi ro", "Ví dụ: máy chỉ dùng nội bộ, thay vào quý 2.")
    review_on = date_field("Ngày xem lại", help_text="Tới ngày này mục quay về Cần xử lý.")

    def clean_review_on(self):
        return _ahead(self.cleaned_data["review_on"])


class CloseForm(NfcMixin, forms.Form):
    reason = _reason_field("Đã làm gì, hoặc vì sao không ảnh hưởng")


class RangeForm(NfcMixin, forms.ModelForm):
    valid_until = date_field("Đồng ý tới ngày", required=False)

    class Meta:
        model = ScanRange
        fields = [
            "network",
            "site",
            "consent",
            "signed_by",
            "valid_until",
            "repeat",
            "depth",
            "is_active",
        ]
        help_texts = {
            "network": "Ví dụ 10.10.0.0/24. Chỉ nhận IP nội bộ, lớn nhất /20.",
            "consent": "Tải văn bản lên Second Brain trước, rồi chọn ở đây.",
            "repeat": "Chạy ở lần mở khung giờ đầu tiên của tuần hoặc của tháng.",
            "depth": "Quét sâu là quét thường rồi kiểm tra thêm bằng Greenbone, mất nhiều giờ.",
        }
        error_messages = {"network": {"required": "Nhập dải mạng"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["site"].empty_label = "Không ghi địa điểm"
        self.fields["consent"].empty_label = "Chưa có, dải này chưa được quét"
        self.fields["consent"].queryset = Document.objects.alive()

    def clean_network(self):
        try:
            network = parse(self.cleaned_data["network"])
        except BadNetwork as problem:
            raise forms.ValidationError(str(problem)) from None
        for row in ScanRange.objects.exclude(pk=self.instance.pk):
            if network.overlaps(ipaddress.ip_network(row.network)):
                raise forms.ValidationError(f"Trùng với dải {row.network} đã khai báo")
        return str(network)

    def clean_depth(self):
        depth = self.cleaned_data["depth"]
        if depth == Depth.DEEP and not Greenbone.objects.exists():
            raise forms.ValidationError("Nối Greenbone trước, ở trang Quét lỗ hổng")
        return depth

    def clean_valid_until(self):
        day = self.cleaned_data["valid_until"]
        return _ahead(day) if day and day != self.instance.valid_until else day

    def clean(self):
        data = super().clean()
        if data.get("consent") and not self.errors:
            if not data["signed_by"]:
                self.add_error("signed_by", "Ghi tên người ký văn bản")
            if not data["valid_until"]:
                self.add_error("valid_until", "Ghi ngày văn bản hết hiệu lực")
        return data


class ExclusionForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = ScanExclusion
        fields = ["network", "reason"]
        help_texts = {"network": "Một IP, ví dụ 10.10.0.9, hoặc một dải, ví dụ 10.10.9.0/24."}
        error_messages = {
            "network": {"required": "Nhập IP hoặc dải", "unique": "Đã có trong danh sách"},
            "reason": {"required": "Ghi lý do", "max_length": "Dài quá 150 ký tự"},
        }

    def clean_network(self):
        try:
            return str(parse(self.cleaned_data["network"], widest=8))
        except BadNetwork as problem:
            raise forms.ValidationError(str(problem)) from None


def _time_field(label):
    return forms.TimeField(
        label=label,
        input_formats=["%H:%M", "%H:%M:%S"],
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        error_messages={"invalid": "Giờ không đúng, ví dụ 22:00", "required": "Chọn giờ"},
    )


class WindowForm(forms.Form):
    days = forms.TypedMultipleChoiceField(
        label="Ngày bắt đầu",
        choices=DAYS,
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "Chọn ít nhất một ngày"},
    )
    start = _time_field("Từ")
    end = _time_field("Tới")

    def clean(self):
        data = super().clean()
        if data.get("start") and data["start"] == data.get("end"):
            self.add_error("end", "Giờ kết thúc phải khác giờ bắt đầu")
        return data
