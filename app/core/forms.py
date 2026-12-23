import unicodedata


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
