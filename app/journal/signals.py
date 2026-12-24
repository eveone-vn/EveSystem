from django.dispatch import Signal

# Gửi kèm entry. Cấu hình vừa đổi mà chưa biết vì sao.
config_changed = Signal()
# Gửi kèm devices. Các thiết bị EveSystem không nghe được tin đăng nhập.
devices_silent = Signal()
