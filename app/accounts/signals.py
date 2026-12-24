from django.dispatch import Signal

# Gửi kèm passkey. Phần cảnh báo nhận tín hiệu này để báo ra các kênh.
passkey_added = Signal()
