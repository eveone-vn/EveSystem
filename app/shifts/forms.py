from django import forms
from django.contrib.auth import get_user_model

from core.forms import NfcMixin
from work.forms import SAFE_HINT

from .models import Handover


class HandoverForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Handover
        fields = ["receiver", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 6})}
        labels = {"receiver": "Giao cho", "note": "Dặn ca sau"}
        help_texts = {
            "note": f"Ví dụ việc cần theo dõi tiếp, ai đang chờ trả lời. {SAFE_HINT}",
        }
        error_messages = {
            "receiver": {"required": "Chọn người nhận ca"},
            "note": {"max_length": "Dài quá 4.000 ký tự"},
        }

    def __init__(self, *args, giver, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["receiver"].queryset = others(giver)
        self.fields["receiver"].empty_label = "Chọn người nhận"
        self.fields["note"].widget.attrs.pop("maxlength", None)


def others(user):
    """Những người giao ca cho được."""
    people = get_user_model().objects.filter(is_active=True)
    return people.exclude(pk=user.pk).order_by("username")
