import re

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from core.forms import NfcMixin

from .models import DeliverySettings

MAX_PEOPLE = 10
PING = re.compile(r"https://hc-ping\.com/([A-Za-z0-9_-]{8,}(?:/[A-Za-z0-9_-]+)?)/?")
UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class SecretField(forms.CharField):
    """Ô nhập khoá. Để trống thì giữ khoá đang dùng, không bao giờ hiện lại khoá đã lưu."""

    def __init__(self, label, help_text=""):
        super().__init__(
            label=label,
            required=False,
            max_length=300,
            help_text=help_text,
            widget=forms.PasswordInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
        )

    def clean(self, value):
        # Google hiện App Password thành bốn nhóm cách nhau, chép sang thường lẫn dấu cách.
        value = "".join(super().clean(value).split())
        if not value.isascii():
            raise ValidationError("Khoá chỉ có chữ không dấu, số, ký hiệu")
        return value


def clean_people(text):
    """Danh sách địa chỉ email cách nhau bằng dấu phẩy, bỏ địa chỉ trùng."""
    people = [item.strip() for item in text.split(",") if item.strip()]
    for person in people:
        try:
            validate_email(person)
        except ValidationError:
            raise ValidationError(f"{person} không phải địa chỉ email") from None
    if len(people) > MAX_PEOPLE:
        raise ValidationError(f"Tối đa {MAX_PEOPLE} người nhận")
    return ", ".join(dict.fromkeys(people))


class ChannelForm(NfcMixin, forms.ModelForm):
    """Phần chung: SECRETS là {tên ô: tên khoá trong DeliverySettings}."""

    SECRETS = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.stored = {name for name, key in self.SECRETS.items() if self.instance.secret(key)}
        for name in self.stored:
            self.fields[name].label += ", đã lưu mã hoá"
            self.fields[name].help_text = "Để trống thì giữ khoá đang dùng."

    def need(self, *names):
        for name in names:
            if name in self.errors or self.cleaned_data.get(name) or name in self.stored:
                continue
            self.add_error(name, "Nhập ô này")

    def save(self, commit=True):
        for name, key in self.SECRETS.items():
            if value := self.cleaned_data[name]:
                self.instance.set_secret(key, value)
        return super().save(commit)


class ChatForm(ChannelForm):
    SECRETS = {"zalo_key": "zalo", "telegram_key": "telegram"}
    zalo_key = SecretField("Khoá Zalo Bot (Bot Token)")
    telegram_key = SecretField("Khoá Telegram (Bot Token)")

    class Meta:
        model = DeliverySettings
        fields = ["chat_kind", "zalo_chat", "telegram_chat"]
        widgets = {"chat_kind": forms.RadioSelect}
        labels = {
            "zalo_chat": "Người hoặc nhóm nhận (chat_id)",
            "telegram_chat": "Người hoặc nhóm nhận (chat_id)",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["chat_kind"].choices = DeliverySettings.Chat.choices
        for name in ("zalo_chat", "telegram_chat"):
            self.fields[name].help_text = "Chưa biết thì lưu khoá trước, sau đó bấm Tìm người nhận."

    def clean(self):
        data = super().clean()
        kind = data.get("chat_kind")
        if kind in ("zalo", "telegram"):
            self.need(f"{kind}_key")
        return data


class MailForm(ChannelForm):
    SECRETS = {"mail_key": "mail"}
    mail_key = SecretField(
        "App Password", "Tạo trong Google Account, mục App passwords. Không dùng mật khẩu Gmail."
    )

    class Meta:
        model = DeliverySettings
        fields = ["mail_user", "mail_to", "report_to"]
        help_texts = {
            "mail_to": "Nhiều người thì cách nhau bằng dấu phẩy.",
            "report_to": "Không bắt buộc. Chỉ gửi khi bấm Gửi báo cáo ở trang Báo cáo.",
        }

    field_order = ["mail_user", "mail_key", "mail_to", "report_to"]

    def clean_mail_to(self):
        return clean_people(self.cleaned_data["mail_to"])

    def clean_report_to(self):
        return clean_people(self.cleaned_data["report_to"])

    def clean(self):
        data = super().clean()
        # Bỏ trống mọi ô địa chỉ là không dùng email nữa.
        if any(data.get(name) for name in ("mail_user", "mail_to", "report_to")):
            self.need("mail_user", "mail_key", "mail_to")
        return data


class HoursForm(forms.ModelForm):
    class Meta:
        model = DeliverySettings
        fields = ["work_from", "work_to", "work_days", "is_morning_on"]
        labels = {"work_from": "Từ", "work_to": "Tới"}
        widgets = {
            name: forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
            for name in ("work_from", "work_to")
        }

    def clean(self):
        data = super().clean()
        start, end = data.get("work_from"), data.get("work_to")
        if start and end and start >= end:
            self.add_error("work_to", "Giờ kết thúc phải sau giờ bắt đầu")
        return data


class PingForm(ChannelForm):
    SECRETS = {"ping_key": "ping", "pause_key": "pause"}
    ping_key = SecretField("Ping URL", "Dạng https://hc-ping.com/... chép từ trang của check.")
    pause_key = SecretField(
        "API key, không bắt buộc", "Loại read-write của project. Có thì tạm dừng được từ đây."
    )

    class Meta:
        model = DeliverySettings
        fields = []

    def clean_ping_key(self):
        value = self.cleaned_data["ping_key"]
        if not value:
            return ""
        found = PING.fullmatch(value)
        if not found:
            raise ValidationError("Địa chỉ phải bắt đầu bằng https://hc-ping.com/")
        return found[1]

    def clean(self):
        data = super().clean()
        self.need("ping_key")
        path = data.get("ping_key") or self.instance.secret("ping")
        if data.get("pause_key") and path and not UUID.fullmatch(path):
            self.add_error("pause_key", "API key chỉ dùng được với ping URL dạng UUID")
        return data
