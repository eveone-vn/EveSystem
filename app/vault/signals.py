from django.dispatch import Signal

# Gửi kèm what, reason. Phần cảnh báo nhận tín hiệu này để báo ra các kênh.
secret_revealed = Signal()
