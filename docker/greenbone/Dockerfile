# syntax=docker/dockerfile:1
# Cổng GMP: nhận kết nối TLS 1.3 của EveSystem, chuyển vào socket của gvmd. Chạy trên VM Greenbone.
FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends socat \
 && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["socat"]
