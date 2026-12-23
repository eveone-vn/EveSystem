from django import forms

from core.forms import NfcMixin
from delivery.forms import clean_people
from work.forms import SAFE_HINT

from .models import ReportNote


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
