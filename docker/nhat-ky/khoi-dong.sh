#!/bin/sh
# Đặt luật chặn bằng quyền root, xong bỏ hết quyền rồi mới chạy. Không đặt được luật thì không chạy.
set -eu
mang=$(printf %s "${EVE_LOG_NETS:-10.0.0.0/8,172.16.0.0/12,192.168.0.0/16}" | tr -d ' ')
muc=${EVE_LOG_RATE:-500}
# Hai giá trị này đi vào luật chặn, nên chỉ nhận đúng dạng.
case $mang in *[!0-9./,]*) echo "EVE_LOG_NETS chỉ gồm các mạng IPv4 cách nhau bằng dấu phẩy" >&2; exit 1 ;; esac
case $muc in *[!0-9]* | 0*) echo "EVE_LOG_RATE phải là số lớn hơn 0" >&2; exit 1 ;; esac
sed "s|@MANG@|$mang|; s|@MUC@|$muc|" /etc/nhat-ky/chi-nhan-vao.nft | nft -f -
exec setpriv --reuid 10001 --regid 10001 --clear-groups --inh-caps=-all --bounding-set=-all --no-new-privs \
  /usr/local/bin/victoria-logs-prod "$@"
