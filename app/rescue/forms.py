import re

from django import forms
from django.contrib.auth.hashers import check_password

from accounts.confirm import ConfirmForm
from core.forms import NfcMixin

from .models import Place, Rescue

HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,98}[A-Za-z0-9])?")
USERNAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@\\-]{0,63}")
FOLDER = re.compile(r"(/[^/\x00-\x1f]+)+")
CLIENT = re.compile(r"[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com")
KEEP = "Để trống thì giữ như cũ."


def _secret(label, auto="new-password"):
    widget = forms.PasswordInput(attrs={"autocomplete": auto, "spellcheck": "false"})
    return forms.CharField(label=label, max_length=128, strip=False, required=False, widget=widget)


def _typed(text):
    """Chép từ giấy, từ trình quản lý mật khẩu thường lẫn dấu cách ở hai đầu."""
    return text.strip()


class PasswordForm(ConfirmForm):
    """Đặt mật khẩu bản cứu hộ. Phải gõ lại để chắc chắn đã cất."""

    again = forms.CharField(
        label="Nhập lại mật khẩu cứu hộ từ nơi vừa cất",
        max_length=64,
        error_messages={"required": "Nhập lại mật khẩu cứu hộ"},
        widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
    )
    field_order = ("again", "password", "code", "passkey")


class PlaceForm(NfcMixin, forms.ModelForm):
    """Phần chung. SECRET là ô bí mật, WHERE là các ô đổi thì phải nhập lại bí mật."""

    SECRET, WHERE = "", ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_secret = self.instance.is_on
        if self.has_secret:
            self.fields[self.SECRET].label += ", đã lưu"
            self.fields[self.SECRET].help_text = KEEP

    def clean(self):
        data = super().clean()
        if data.get(self.SECRET) or self.SECRET in self.errors:
            return data
        if not self.has_secret:
            self.add_error(self.SECRET, "Nhập ô này")
        elif any(name in self.changed_data for name in self.WHERE):
            # Không thì ai đổi được địa chỉ là lừa được EveSystem gửi mật khẩu cũ sang máy khác.
            self.add_error(self.SECRET, "Đã đổi nơi đến hoặc tài khoản thì phải nhập lại ô này")
        return data


class NasForm(PlaceForm):
    SECRET, WHERE = "secret", ("host", "port", "username")
    secret = _secret("Mật khẩu của tài khoản đó")

    class Meta:
        model = Place
        fields = ["host", "port", "username", "folder", "has_repo"]
        help_texts = {
            "host": "IP hoặc tên máy trong mạng nội bộ.",
            "username": "Tạo riêng một tài khoản cho EveSystem, không thuộc nhóm administrators.",
            "folder": "Shared Folder đứng đầu, ví dụ /EveBackup hoặc /EveBackup/vm1.",
        }

    field_order = ["host", "port", "username", "secret", "folder", "has_repo"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("host", "username", "folder"):
            self.fields[name].required = True
        self.fields["port"].min_value = 1
        self.fields["port"].widget.attrs |= {"min": 1, "max": 65535}

    def _match(self, name, pattern, problem):
        value = self.cleaned_data[name].strip()
        if not pattern.fullmatch(value):
            raise forms.ValidationError(problem)
        return value

    def clean_host(self):
        return self._match("host", HOST, "Chỉ nhận IP hoặc tên máy, ví dụ 10.10.0.20")

    def clean_username(self):
        return self._match("username", USERNAME, "Tên tài khoản có ký tự lạ")

    def clean_port(self):
        if not 0 < self.cleaned_data["port"] < 65536:
            raise forms.ValidationError("Cổng từ 1 tới 65535")
        return self.cleaned_data["port"]

    def clean_folder(self):
        folder = self._match("folder", FOLDER, "Bắt đầu bằng dấu /, ví dụ /EveBackup")
        if ".." in folder.split("/") or "." in folder.split("/"):
            raise forms.ValidationError("Đường dẫn không được có . hoặc ..")
        return folder


class DriveForm(PlaceForm):
    SECRET, WHERE = "secret", ("client_id",)
    secret = _secret("Client secret", "off")
    rescue = _secret("Mật khẩu cứu hộ đang cất", "off")

    class Meta:
        model = Place
        fields = ["client_id", "has_repo"]

    field_order = ["client_id", "secret", "has_repo", "rescue"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client_id"].required = True
        self.fields["client_id"].widget.attrs["autocomplete"] = "off"
        self.fields[
            "rescue"
        ].help_text = "File trên Google Drive chỉ mở được bằng mật khẩu này, mất là không cứu được."
        if self.has_secret:
            del self.fields["rescue"]

    def clean_client_id(self):
        value = self.cleaned_data["client_id"].strip()
        if not CLIENT.fullmatch(value):
            raise forms.ValidationError("Client ID có dạng 1234-abc.apps.googleusercontent.com")
        return value

    def clean_secret(self):
        value = _typed(self.cleaned_data["secret"])
        if not value.isascii():
            raise forms.ValidationError("Client secret chỉ có chữ không dấu, số, ký hiệu")
        return value

    def clean_rescue(self):
        value = _typed(self.cleaned_data["rescue"]).upper()
        if not check_password(value, Rescue.load().password_hash):
            raise forms.ValidationError("Không đúng mật khẩu cứu hộ đang dùng")
        return value


FORMS = {Place.Kind.NAS: NasForm, Place.Kind.DRIVE: DriveForm}
