"""Cấu hình cho container cong. Một tiến trình giữ mọi phiên nên ngắt được hết một lần."""

from runpy import run_path

_web = run_path("gunicorn.conf.py")

bind = _web["bind"]
workers = 1
worker_class = "asgi"
worker_tmp_dir = _web["worker_tmp_dir"]
timeout = _web["timeout"]
control_socket_disable = True
accesslog = "-"
logger_class = _web["QuietLogger"]
# Không thay tiến trình định kỳ: làm vậy là cắt ngang phiên SSH đang mở.
max_requests = 0
# Dán một đoạn lệnh dài cũng không tới mức này.
websocket_max_message_size = 64 * 1024
asgi_lifespan = "on"
