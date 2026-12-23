from gunicorn.glogging import Logger

INBOX = "/nhan/"


class QuietLogger(Logger):
    """Địa chỉ NAS gọi vào có mã bí mật, không để mã đó nằm trong nhật ký."""

    def atoms(self, resp, req, environ, request_time):
        found = super().atoms(resp, req, environ, request_time)
        if environ.get("PATH_INFO", "").startswith(INBOX):
            found |= {"r": f"{environ['REQUEST_METHOD']} {INBOX}(ẩn)", "U": "", "q": ""}
        return found


bind = "0.0.0.0:8000"
workers = 2
threads = 4
worker_class = "gthread"
worker_tmp_dir = "/dev/shm"  # noqa: S108
timeout = 60
# Không dùng cổng điều khiển của Gunicorn, bớt một lối vào.
control_socket_disable = True
accesslog = "-"
logger_class = QuietLogger
# Thay vòng đời tiến trình định kỳ để bộ nhớ không phình dần.
max_requests = 2000
max_requests_jitter = 200
