# syntax=docker/dockerfile:1
FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS nen
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

FROM nen AS thu-vien
RUN python -m venv --without-pip /venv
COPY requirements.txt /tmp/
RUN pip --python /venv/bin/python install --require-hashes --only-binary :all: -r /tmp/requirements.txt

FROM nen AS ung-dung
# Thư viện dàn trang, WeasyPrint cần để tạo PDF. nftables để cong-ai, gui-tin tự chặn đường tới mạng nội bộ.
RUN apt-get update \
 && apt-get install -y --no-install-recommends nftables libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin eve \
 && install -d -o eve -g eve /srv/static /srv/media /srv/cong /srv/cuu-ho /srv/khoi-phuc /srv/yeu-cau /srv/muc-tieu /ket-noi
COPY --from=thu-vien /venv /venv
ENV PATH=/venv/bin:$PATH STATIC_ROOT=/srv/static MEDIA_ROOT=/srv/media RECORDING_ROOT=/srv/cong/phien CONFIG_ROOT=/srv/cong/cau-hinh RESCUE_ROOT=/srv/cuu-ho RESTORE_ROOT=/srv/khoi-phuc XDG_CACHE_HOME=/tmp
WORKDIR /app
COPY . /app
RUN python -m compileall -q /app
USER eve
CMD ["gunicorn", "eve.wsgi:application"]

# Bản dùng để kiểm tra code, không chạy thật.
FROM ung-dung AS kiem-tra
USER root
RUN python -m venv /cong-cu && /cong-cu/bin/pip install --require-hashes --only-binary :all: -r requirements-dev.txt
USER eve

# Bản chạy thật. Bỏ pip vì không cần tới, tránh kẻ xấu dùng nó để cài thêm.
FROM ung-dung AS chay
USER root
RUN rm -rf /usr/local/bin/pip* /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/ensurepip
USER eve

# Bản chạy thật kèm rclone, chỉ cho hai container chép backup ra Synology, Google Drive.
FROM rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134 AS rclone

FROM chay AS chep
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
