from django.dispatch import Signal

# Gửi kèm session. Cookie của màn hình giám sát vừa được dùng ở máy khác.
wall_moved = Signal()
