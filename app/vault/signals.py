from django.dispatch import Signal

# Gửi kèm what, reason. Phần cảnh báo nhận tín hiệu này để báo ra các kênh.
secret_revealed = Signal()

# Gửi kèm device, name. Khoá máy chủ SSH hoặc chứng chỉ RDP của thiết bị khác với lần đã xác nhận.
host_key_changed = Signal()
