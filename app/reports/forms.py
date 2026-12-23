from django import forms

from core.forms import NfcMixin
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
