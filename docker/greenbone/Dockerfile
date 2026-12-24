# syntax=docker/dockerfile:1
# Cổng GMP: nhận kết nối TLS 1.3 của EveSystem, chuyển vào socket của gvmd. Chạy trên VM Greenbone.
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends socat \
 && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["socat"]
