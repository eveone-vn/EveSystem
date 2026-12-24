from django import forms

from core.forms import NfcMixin
from delivery.forms import SecretField
from playbooks.rules import Platform

from .models import AiSettings, Job, Way

PERIODS = [(7, "7 ngày qua"), (30, "30 ngày qua"), (90, "90 ngày qua")]
BIG = {"rows": 10}


class QuestionForm(NfcMixin, forms.Form):
    text = forms.CharField(
        label="Câu hỏi",
        max_length=2000,
        help_text="Ví dụ: lần trước VPN chi nhánh 1 mất kết nối xử lý thế nào?",
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Nhập câu hỏi", "max_length": "Dài quá 2.000 ký tự"},
    )


class PasteForm(NfcMixin, forms.Form):
    LABELS = {
        Job.EXPLAIN: ("Đoạn lỗi, nhật ký", "Dán đoạn có lỗi, kèm vài dòng trước đó nếu có."),
        Job.TRANSLATE: (
            "Thông báo cần dịch",
            "Email của hãng, thông báo bảo mật, ghi chú bản mới.",
        ),
        Job.SUGGEST: ("Tình huống", "Thiết bị nào, triệu chứng gì, đã thử gì."),
    }
    text = forms.CharField(
        max_length=30_000,
        widget=forms.Textarea(attrs=BIG),
        error_messages={"required": "Chưa có nội dung", "max_length": "Dài quá, bỏ bớt"},
    )

    def __init__(self, *args, job, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].label, self.fields["text"].help_text = self.LABELS[job]


class DraftForm(NfcMixin, forms.Form):
    platform = forms.ChoiceField(label="Hãng", choices=Platform.choices)
    text = forms.CharField(
        label="Kịch bản cần làm gì",
        max_length=3000,
        help_text="Ví dụ: chặn một IP lạ trong 1 ngày, xem lại danh sách sau khi chặn.",
        widget=forms.Textarea(attrs={"rows": 5}),
        error_messages={"required": "Ghi kịch bản cần làm gì", "max_length": "Dài quá"},
    )


class PeriodForm(forms.Form):
    days = forms.TypedChoiceField(label="Khoảng thời gian", choices=PERIODS, coerce=int)


class HideForm(NfcMixin, forms.Form):
    text = forms.CharField(
        label="Chữ cần che thêm",
        min_length=2,
        max_length=300,
        help_text="Chép đúng chữ như trong bản gốc. Che rồi thì không lấy lại được.",
        error_messages={"required": "Nhập chữ cần che", "min_length": "Cần ít nhất 2 ký tự"},
    )


class EditForm(NfcMixin, forms.Form):
    question = forms.CharField(
        label="Câu hỏi",
        max_length=3000,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Nhập câu hỏi"},
    )
    data = forms.CharField(
        label="Nội dung kèm theo",
        required=False,
        max_length=30_000,
        widget=forms.Textarea(attrs={"rows": 14}),
    )


class KeyForm(forms.Form):
    key = SecretField("API key của OpenAI", "Bắt đầu bằng sk-. Lưu xong không hiện lại.")


class UseForm(forms.ModelForm):
    """Chọn đường dùng, model, trần tiền. Chuyển sang API key luôn là do anh tự bấm."""

    class Meta:
        model = AiSettings
        fields = ("way", "chatgpt_model", "openai_model", "monthly_usd")
        widgets = {"way": forms.RadioSelect}
        help_texts = {
            "monthly_usd": "Báo ở 80%, ngừng gọi ở 100%. Chỉ tính khi dùng API key.",
        }

    def __init__(self, *args, has_key, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_key = has_key
        listed = [(name, name) for name in self.instance.listed]
        self.fields["chatgpt_model"] = forms.ChoiceField(
            label="Model khi dùng gói ChatGPT",
            required=False,
            choices=[("", "Tự chọn model đầu danh sách"), *listed],
        )

    def clean_way(self):
        way = self.cleaned_data["way"]
        if way == Way.OPENAI and not self.has_key:
            raise forms.ValidationError("Chưa có API key. Lưu API key trước")
        return way
