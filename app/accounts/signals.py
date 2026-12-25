from django.dispatch import Signal

# Gửi kèm passkey. Phần cảnh báo nhận tín hiệu này để báo ra các kênh.
passkey_added = Signal()
# Gửi kèm user. Mọi phiên khác của người này hết hiệu lực từ lúc đó.
password_changed = Signal()
# Gửi kèm username. Mật khẩu đang bị dò từ nhiều địa chỉ lạ cùng lúc.
guessed = Signal()
