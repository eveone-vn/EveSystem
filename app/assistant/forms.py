import re

from django import forms

from core.forms import NfcMixin
from delivery.forms import SecretField
from gateway.net import AiError
from gateway.ollama import check_address
from playbooks.rules import Platform

from . import prices
from .models import PAID, AiSettings, Job, Way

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
    """Một form cho mỗi hãng tính tiền theo API key."""

    STARTS = {Way.OPENAI: "sk-", Way.CLAUDE: "sk-ant-", Way.DEEPSEEK: "sk-"}

    def __init__(self, way, data=None):
        # Ba form nằm chung một trang nên id phải khác nhau.
        super().__init__(data, auto_id=f"id_{way}_%s")
        self.way = way
        start = self.STARTS[way]
        self.fields["key"] = SecretField(
            "API key", f"Bắt đầu bằng {start}. Lưu xong không hiện lại."
        )
        if way == Way.DEEPSEEK:
            self.fields["agreed"] = forms.BooleanField(
                label="Tôi hiểu DeepSeek xử lý nội dung tại Trung Quốc",
                error_messages={"required": "Đánh dấu xác nhận rồi mới lưu được API key"},
            )

    def clean_key(self):
        if not self.cleaned_data["key"]:
            raise forms.ValidationError("Nhập API key")
        return self.cleaned_data["key"]


class OllamaForm(forms.Form):
    url = forms.CharField(
        label="Địa chỉ máy chạy Ollama",
        max_length=60,
        help_text="IP nội bộ kèm cổng, ví dụ http://10.0.0.5:11434. "
        "Phải trùng dòng EVE_OLLAMA trong file .env",
        error_messages={"required": "Nhập địa chỉ"},
        widget=forms.TextInput(attrs={"inputmode": "url", "autocomplete": "off"}),
    )

    def clean_url(self):
        url = self.cleaned_data["url"].rstrip("/")
        url = url if "://" in url else f"http://{url}"
        if any(name in url for name in ("//localhost", "//127.", "//0.0.0.0")):
            # Trong container, localhost là chính container đó.
            raise forms.ValidationError(
                "EveSystem chạy trong container nên không dùng được localhost. "
                "Nhập IP của máy chạy Ollama trong mạng nội bộ"
            )
        try:
            return check_address(url if re.search(r":\d+$", url) else f"{url}:11434")
        except AiError as problem:
            raise forms.ValidationError(problem.text) from None


class UseForm(forms.ModelForm):
    """Chọn đường dùng, model, trần tiền. Chuyển sang API key luôn là do anh tự bấm."""

    class Meta:
        model = AiSettings
        fields = (
            "way",
            "chatgpt_model",
            "openai_model",
            "claude_model",
            "deepseek_model",
            "ollama_model",
            "monthly_usd",
        )
        widgets = {"way": forms.RadioSelect}
        help_texts = {
            "monthly_usd": "Tính chung OpenAI, Claude, DeepSeek. Báo ở 80%, ngừng gọi ở 100%.",
        }

    def __init__(self, *args, keys, **kwargs):
        """keys: các hãng đã lưu API key."""
        super().__init__(*args, **kwargs)
        self.keys = keys
        listed = {
            "chatgpt_model": ("Model của gói ChatGPT", self.instance.listed),
            "ollama_model": ("Model trong Ollama", self.instance.ollama_listed),
        }
        for name, (label, models) in listed.items():
            choices = [("", "Tự chọn model đầu danh sách"), *((name, name) for name in models)]
            self.fields[name] = forms.ChoiceField(label=label, required=False, choices=choices)
        for way, models in prices.BY_WAY.items():
            name = f"{way}_model"
            self.fields[name] = forms.ChoiceField(
                label=self.fields[name].label,
                choices=prices.choices(models),
                help_text="Giá cho một triệu token, khoảng 2 tới 3 triệu ký tự tiếng Việt",
            )

    def model_fields(self):
        """Trang chỉ hiện ô chọn model của cách đang chọn."""
        return [(way, self[f"{way}_model"]) for way in Way.values]

    def clean_way(self):
        way = self.cleaned_data["way"]
        if way in PAID and way not in self.keys:
            raise forms.ValidationError(f"Chưa có {Way(way).label}. Lưu API key trước")
        if way == Way.OLLAMA and not self.instance.ollama_url:
            raise forms.ValidationError("Chưa có địa chỉ Ollama. Lưu địa chỉ trước")
        return way
