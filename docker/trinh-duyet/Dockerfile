# syntax=docker/dockerfile:1
# Trình duyệt để mở trang quản trị của thiết bị ngay trong EveSystem. Mỗi phiên một Chromium, xong là xoá.
FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# fonts-droid-fallback cho trang quản trị có chữ Trung Quốc.
RUN apt-get update \
 && apt-get install -y --no-install-recommends chromium fonts-dejavu-core fonts-droid-fallback fonts-liberation nftables openbox tigervnc-standalone-server x11-xkb-utils xkb-data \
 && rm -rf /var/lib/apt/lists/* /usr/local/bin/pip* /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/ensurepip
COPY chinh-sach.json /etc/chromium/policies/managed/eve.json
COPY openbox.xml chi-nhan-vao.nft khoi-dong.sh /etc/trinh-duyet/
COPY browser.py /srv/
WORKDIR /srv
CMD ["sh", "/etc/trinh-duyet/khoi-dong.sh"]
