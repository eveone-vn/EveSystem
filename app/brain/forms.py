from django import forms

from core.forms import NfcMixin
from masking import secrets

from .documents import MAX_MB
from .models import Document, Page


def _limits(form):
    for field in form.fields.values():
        limit = getattr(field, "max_length", None)
        if limit:
            message = f"Dài quá {limit:,} ký tự".replace(",", ".")
            field.error_messages["max_length"] = message
            for validator in field.validators:
                if getattr(validator, "code", "") == "max_length":
                    validator.message = message


def refuse_secrets(text, where="dòng"):
    """Không lưu khi thấy mật khẩu. Chỉ rõ dòng, không nhắc lại nội dung của dòng đó."""
    found = sorted({secret.line for secret in secrets.find(text)})
    if found:
        listed = ", ".join(map(str, found[:5])) + ("…" if len(found) > 5 else "")
        place = f"{where} {listed}" if "\n" in text else "chỗ này"
        raise forms.ValidationError(
            f"Chưa lưu được: {place} giống mật khẩu hoặc khoá. "
            "Second Brain không giữ mật khẩu, xoá hoặc viết khác đi rồi lưu lại.",
            code="secret",
        )


class PageForm(NfcMixin, forms.ModelForm):
    summary = forms.CharField(
        label="Đã sửa gì",
        max_length=150,
        required=False,
        help_text="Hiện trong lịch sử sửa. Có thể để trống.",
    )
    # Bản mà người dùng đang nhìn khi bắt đầu sửa, để biết có ai sửa xen vào không.
    base = forms.IntegerField(widget=forms.HiddenInput, required=False, min_value=0)

    class Meta:
        model = Page
        fields = ["title", "body", "device", "site"]
        labels = {
            "device": "Ghi chú cho thiết bị",
            "site": "Ghi chú cho địa điểm",
        }
        widgets = {"body": forms.Textarea(attrs={"rows": 18})}
        help_texts = {
            "body": "Gõ [[tên trang]] để nối tới trang, thiết bị, địa điểm khác. "
            "Đầu dòng: # là tiêu đề, - là danh sách.",
        }
        error_messages = {
            "title": {"required": "Nhập tiêu đề"},
            "body": {"required": "Nhập nội dung"},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["device"].empty_label = "Không gắn"
        self.fields["site"].empty_label = "Không gắn"
        _limits(self)

    def clean_title(self):
        title = " ".join(self.cleaned_data["title"].split())
        if set("[]|") & set(title):
            raise forms.ValidationError("Tiêu đề không dùng các dấu [ ] |")
        refuse_secrets(title)
        others = Page.every.alive().filter(owner=self.instance.owner_id, title__iexact=title)
        if others.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Đã có trang tên này")
        return title

    def clean_body(self):
        body = self.cleaned_data["body"].replace("\r\n", "\n").replace("\0", "")
        refuse_secrets(body)
        return body

    def clean_summary(self):
        summary = self.cleaned_data["summary"]
        refuse_secrets(summary)
        return summary


class DocumentForm(NfcMixin, forms.Form):
    file = forms.FileField(
        label="Tài liệu",
        help_text=f"PDF, Word (.docx), Excel (.xlsx), .md, .txt. Tối đa {MAX_MB} MB.",
        error_messages={"required": "Chọn một file", "empty": "File này rỗng"},
        widget=forms.FileInput(
            attrs={"accept": ".pdf,.docx,.xlsx,.md,.txt", "data-max-mb": MAX_MB}
        ),
    )
    note = forms.CharField(
        label="Ghi chú",
        max_length=Document._meta.get_field("note").max_length,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Ví dụ: hướng dẫn của hãng, bản nào, dùng cho máy nào.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _limits(self)

    def clean_note(self):
        note = self.cleaned_data["note"]
        refuse_secrets(note)
        return note
