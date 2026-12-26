import hashlib
import json
import unicodedata

from django import forms


def nfc(text):
    """Đưa chữ có dấu về một dạng.

    Unikey, máy Mac có thể gửi chữ "ế" thành chữ e kèm hai dấu rời. Nhìn giống hệt nhau
    nhưng cơ sở dữ liệu coi là chữ khác, nên tìm không ra, không nhận ra tên trùng.
    """
    return unicodedata.normalize("NFC", text)


class NfcMixin:
    """Dùng cho mọi biểu mẫu nhận chữ của người dùng, trừ mật khẩu."""

    def __init__(self, data=None, *args, **kwargs):
        if hasattr(data, "setlist"):
            data = data.copy()
            for name, values in data.lists():
                data.setlist(name, [nfc(value) for value in values])
        elif data:
            data = {
                name: nfc(value) if isinstance(value, str) else value
                for name, value in data.items()
            }
        super().__init__(data, *args, **kwargs)


class FreshMixin:
    """Hai người cùng mở một biểu mẫu sửa, người lưu sau không ghi đè lên phần người trước vừa lưu.

    Ô ẩn seen giữ dấu vân tay từng ô lúc mở trang. Lúc lưu, ô nào người khác vừa đổi mà người này
    không đụng tới thì lấy giá trị mới. Cả hai cùng đổi thì dừng lại hỏi, bấm lưu lần nữa là đồng ý
    dùng phần của mình. Đặt đứng đầu danh sách kế thừa, sau khi các ô đã có đủ.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["seen"] = forms.CharField(required=False, widget=forms.HiddenInput)
        now = {name: _plain(self[name], self[name].initial) for name in self._shared}
        marks = json.dumps({name: _mark(value) for name, value in now.items()})
        self.initial["seen"], self._clashes = marks, {}
        if self.is_bound:
            self.data = self.data.copy()
            self._take_newer(now)
            self.data["seen"] = marks

    @property
    def _shared(self):
        # Ô đánh dấu được tính ra từ ô khác, bỏ qua.
        return [
            name
            for name, field in self.fields.items()
            if name != "seen" and not isinstance(field, forms.BooleanField)
        ]

    def _take_newer(self, now):
        try:
            seen = dict(json.loads(self.data.get("seen", "")))
        except (ValueError, TypeError):
            # Trang mở từ bản cũ, chưa có ô này.
            return
        for name, value in now.items():
            if seen.get(name, _mark(value)) == _mark(value):
                continue
            mine = _plain(self[name], self.data.get(name))
            if _mark(mine) == seen[name]:
                self.data[name] = value
            elif mine != value:
                self._clashes[name] = value

    def clean(self):
        data = super().clean()
        for name, value in self._clashes.items():
            shown = dict(getattr(self.fields[name], "choices", ())).get(value, value)
            self.add_error(
                name,
                f"Người khác vừa đổi ô này thành: {shown or 'để trống'}. "
                "Gộp lại nếu cần, bấm lưu lần nữa thì dùng nội dung đang nhập",
            )
        return data


def _plain(box, value):
    """Giá trị của một ô dưới dạng chữ, giống nhau dù lấy từ cơ sở dữ liệu hay từ trình duyệt."""
    shown = box.field.widget.format_value(box.field.prepare_value(value))
    if isinstance(shown, list):
        shown = shown[0] if shown else ""
    return str(shown or "").replace("\r\n", "\n").strip()


def _mark(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]
