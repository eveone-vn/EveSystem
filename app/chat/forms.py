from django import forms

from assistant.gather import HIDDEN
from core.forms import NfcMixin

MOST_LETTERS = 10_000


class TalkForm(NfcMixin, forms.Form):
    text = forms.CharField(
        label="Nhắn cho trợ lý",
        max_length=MOST_LETTERS,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Hỏi, hoặc giao việc"}),
        error_messages={
            "required": "Nhập câu hỏi",
            "max_length": "Dài quá 10.000 chữ, bỏ bớt phần không cần",
        },
    )
    planning = forms.BooleanField(label="Chỉ lập kế hoạch, không làm gì", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Ô nhiều dòng gửi xuống dòng thành 2 ký tự nên máy chủ là nơi đếm đúng.
        self.fields["text"].widget.attrs.pop("maxlength", None)

    def clean_text(self):
        return self.cleaned_data["text"].replace("\r\n", "\n").replace("\0", "")


class PhotoForm(TalkForm):
    is_covered = forms.BooleanField(
        label="Tôi đã bôi kín mọi chỗ không nên gửi",
        error_messages={"required": "Đánh dấu ô này sau khi đã xem lại ảnh"},
    )

    field_order = ["text", "is_covered", "planning"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].label = "Câu hỏi về ảnh này"
        self.fields["text"].widget.attrs["placeholder"] = "Ví dụ: lỗi này nghĩa là gì?"


class CoverForm(NfcMixin, forms.Form):
    text = forms.CharField(
        label="Chữ cần che thêm",
        min_length=2,
        max_length=200,
        help_text="Chép đúng đoạn chữ trên trang. EveSystem nhớ để lần sau che luôn.",
        error_messages={
            "required": "Nhập đoạn cần che",
            "min_length": "Nhập ít nhất 2 chữ",
            "max_length": "Dài quá 200 chữ",
        },
    )

    def clean_text(self):
        text = self.cleaned_data["text"]
        if text in HIDDEN:
            raise forms.ValidationError("Đoạn này đã che rồi")
        return text
