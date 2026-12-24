# syntax=docker/dockerfile:1
# Bộ quét: nmap kèm một chương trình nhỏ nhận lệnh. Không có Django, không có thư viện ngoài.
FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends nmap nftables \
 && rm -rf /var/lib/apt/lists/* /usr/local/bin/pip* /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/ensurepip
# 1.000 cổng hay gặp nhất theo nmap, thêm cổng quản trị của thiết bị mạng, cổng của vài dịch vụ hay để hở.
RUN mkdir /etc/bo-quet \
 && nmap --unprivileged -n -Pn --top-ports 1000 -oX - 127.0.0.1 | sed -n 's/.*<scaninfo .*services="\([^"]*\)".*/\1/p' > /etc/bo-quet/cong \
 && test "$(wc -c < /etc/bo-quet/cong)" -gt 3000 \
 && sed -i 's/$/,2375,2376,4786,6379,8291,8728,8729,9200,10443,11211,27017/' /etc/bo-quet/cong
COPY docker/bo-quet/chi-mang-noi-bo.nft docker/bo-quet/khoi-dong.sh /etc/bo-quet/
COPY app/scanner /srv/scanner
WORKDIR /srv
CMD ["sh", "/etc/bo-quet/khoi-dong.sh"]
