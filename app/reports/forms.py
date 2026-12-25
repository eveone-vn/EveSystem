from django import forms

from core.forms import NfcMixin
from delivery.forms import clean_people
from work.forms import SAFE_HINT

from . import fields, package
from .models import IncidentBrief, ReportNote


class NoteForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = ReportNote
        fields = ["text"]
        labels = {"text": "Phần này nằm ở đầu bản PDF"}
        help_texts = {"text": SAFE_HINT}
        widgets = {"text": forms.Textarea(attrs={"rows": 5})}
        error_messages = {"text": {"max_length": "Dài quá 4.000 ký tự"}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].widget.attrs.pop("maxlength", None)


class SendForm(NfcMixin, forms.Form):
    """Hai ô này nằm ở khung khác nhưng gửi đi cùng biểu mẫu nhận xét."""

    to = forms.CharField(
        label="Gửi tới", max_length=500, help_text="Nhiều người thì cách nhau bằng dấu phẩy."
    )
    subject = forms.CharField(label="Tiêu đề", max_length=200)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs |= {"form": "bao-cao", "autocomplete": "off"}

    def clean_to(self):
        return clean_people(self.cleaned_data["to"])


class BriefForm(NfcMixin, forms.ModelForm):
    # Lúc mở trang ra sửa, để không ghi đè bản người khác vừa lưu.
    seen = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = IncidentBrief
        fields = ["what", "impact", "cause", "fix", "prevent", "in_monthly"]
        help_texts = {
            "what": SAFE_HINT,
            "cause": "Chưa rõ thì ghi chưa rõ, đang kiểm tra tới đâu.",
            "prevent": "Việc cần làm để không lặp lại, ai làm, khi nào xong.",
        }
        widgets = {
            name: forms.Textarea(attrs={"rows": rows})
            for name, rows in (("what", 7), ("impact", 3), ("cause", 4), ("fix", 4), ("prevent", 3))
        }
        error_messages = {
            name: {"required": "Ghi diễn biến của sự cố", "max_length": "Dài quá 4.000 ký tự"}
            for name in ("what", "impact", "cause", "fix", "prevent")
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.pop("maxlength", None)
        self.fields["seen"].initial = self.stamp

    @property
    def stamp(self):
        return self.instance.saved_at.isoformat() if self.instance.pk else ""

    def clean(self):
        data = super().clean()
        if data.get("seen", "") != self.stamp:
            row = self.instance
            raise forms.ValidationError(
                f"{row.author.shown_name} vừa lưu bản khác. Sao chép phần anh đang viết,"
                " mở lại trang rồi ghi thêm vào"
                if row.pk
                else "Bản tóm tắt này vừa bị xoá. Bấm Lưu lần nữa để tạo lại"
            )
        return data


class TemplateForm(NfcMixin, forms.Form):
    kind = forms.ChoiceField(choices=fields.Kind.choices, widget=forms.HiddenInput)
    file = forms.FileField(
        label="File Word .docx hoặc Excel .xlsx",
        max_length=150,
        help_text=f"Tối đa {package.MAX_MB} MB, không có macro.",
        error_messages={
            "required": "Chọn một file",
            "empty": "File này rỗng",
            "max_length": "Tên file quá dài",
        },
        widget=forms.FileInput(
            attrs={"data-max-mb": package.MAX_MB, "accept": f".{package.WORD},.{package.EXCEL}"}
        ),
    )

    def clean(self):
        data = super().clean()
        file, kind = data.get("file"), data.get("kind")
        if not file or not kind:
            return data
        if file.size > package.MAX_MB * 1024 * 1024:
            self.add_error("file", f"File lớn hơn {package.MAX_MB} MB")
            return data
        try:
            data["format"], data["content"] = fields.accept(kind, file.read())
        except package.Refused as problem:
            self.add_error("file", str(problem))
        else:
            if not file.name.lower().endswith(f".{data['format']}"):
                self.add_error("file", f"Tên file phải có đuôi .{data['format']}")
        return data
