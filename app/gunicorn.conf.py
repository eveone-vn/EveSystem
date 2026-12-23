bind = "0.0.0.0:8000"
workers = 2
threads = 4
worker_class = "gthread"
worker_tmp_dir = "/dev/shm"  # noqa: S108
timeout = 60
# Không dùng cổng điều khiển của Gunicorn, bớt một lối vào.
control_socket_disable = True
accesslog = "-"
# Thay vòng đời tiến trình định kỳ để bộ nhớ không phình dần.
max_requests = 2000
max_requests_jitter = 200
