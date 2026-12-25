from django import forms

from core.forms import NfcMixin

from .models import Contact


class ContactForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Contact
        fields = ["mail", "fanpage", "zalo"]
