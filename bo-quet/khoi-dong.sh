#!/bin/sh
# Đặt luật chặn bằng quyền root, xong bỏ hết quyền rồi mới chạy. Không đặt được luật thì không chạy.
set -eu
nft -f /etc/bo-quet/chi-mang-noi-bo.nft
exec setpriv --reuid 10001 --regid 10001 --clear-groups --inh-caps=-all --bounding-set=-all --no-new-privs \
  python -m scanner.server
