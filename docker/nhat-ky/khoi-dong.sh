#!/bin/sh
# Đặt luật chặn bằng quyền root, xong bỏ hết quyền rồi mới chạy. Không đặt được luật thì không chạy.
set -eu
nft -f /etc/nhat-ky/chi-nhan-vao.nft
exec setpriv --reuid 10001 --regid 10001 --clear-groups --inh-caps=-all --bounding-set=-all --no-new-privs \
  /usr/local/bin/victoria-logs-prod "$@"
