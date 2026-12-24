#!/usr/bin/env bash
# Dựng Greenbone Community Edition trên một VM riêng, mở cổng GMP cho đúng một máy là EveSystem.
#   sudo ./cai-dat.sh <IP của máy chủ EveSystem>
# Chạy lại được nhiều lần: giữ chứng chỉ cũ, đặt lại mật khẩu của tài khoản evesystem.
set -euo pipefail
cd "$(dirname "$0")"

loi() { echo "LỖI: $*" >&2; exit 1; }
mat_khau() { openssl rand -hex 24; }

EVE_IP="${1:-}"
so='[0-9]{1,3}'
[[ "$EVE_IP" =~ ^(10\.$so|172\.(1[6-9]|2[0-9]|3[01])|192\.168)\.$so\.$so$ ]] \
  || loi "ghi IP nội bộ của EveSystem, ví dụ: sudo ./cai-dat.sh 192.168.1.20"
[ "$(id -u)" = 0 ] || loi "chạy bằng sudo"
command -v openssl >/dev/null || loi "thiếu openssl, chạy: apt install openssl"
docker compose version >/dev/null 2>&1 || loi "chưa có Docker Compose, cài Docker Engine trước"
ram=$(awk '/MemTotal/ {print int($2 / 1048576)}' /proc/meminfo)
dia=$(df --output=avail -BG . | tail -1 | tr -dc 0-9)
[ "$ram" -ge 3 ] || loi "cần ít nhất 4 GB RAM, nên có 8 GB"
[ "$dia" -ge 20 ] || loi "ổ đĩa còn ${dia} GB, cần ít nhất 20 GB, nên có 60 GB"

goc=/opt/greenbone
install -d -m 700 "$goc" "$goc/khoa"
install -d "$goc/cong-gmp"
cp Dockerfile "$goc/cong-gmp/"
cp compose.override.yaml "$goc/"
cd "$goc"
printf 'EVE_IP=%s\n' "$EVE_IP" > .env

echo "1/5 Tải file Compose chính thức của Greenbone"
curl -fsSL --proto '=https' -o compose.yaml.moi \
  https://greenbone.github.io/docs/latest/_static/compose.yaml
grep -q '^ *gvmd_socket_vol:' compose.yaml.moi \
  || loi "file Compose của Greenbone đã đổi cách đặt tên, cần cập nhật bộ cài này"
[ ! -f compose.yaml ] || cp compose.yaml compose.yaml.cu
mv compose.yaml.moi compose.yaml

echo "2/5 Tạo chứng chỉ"
if [ ! -s khoa/cong-gmp.key ]; then
  (umask 077; openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 3650 \
    -subj "/CN=evesystem-greenbone" -keyout khoa/cong-gmp.key -out khoa/cong-gmp.crt 2>/dev/null)
fi

echo "3/5 Tải, chạy các container (vài GB, chờ 10 tới 30 phút)"
docker compose config --quiet
docker compose pull --quiet --ignore-buildable
docker compose up -d --build --quiet-pull

echo "4/5 Chờ Greenbone mở cơ sở dữ liệu"
gvmd() { docker compose exec -T -u gvmd gvmd gvmd "$@"; }
for lan in $(seq 180); do
  if gvmd --get-users 2>/dev/null | grep -q '^admin'; then break; fi
  [ "$lan" -lt 180 ] || loi "quá 30 phút chưa xong, xem: cd $goc && docker compose logs gvmd"
  sleep 10
done

echo "5/5 Đặt mật khẩu"
# Greenbone dựng sẵn admin với mật khẩu admin, phải đổi ngay.
admin=$(mat_khau)
gvmd --user=admin --new-password="$admin" >/dev/null
eve=$(mat_khau)
if gvmd --get-users | grep -q '^evesystem'; then
  gvmd --user=evesystem --new-password="$eve" >/dev/null
else
  gvmd --create-user=evesystem --role=User --password="$eve" >/dev/null
fi

ip_nay=$(ip -4 route get "$EVE_IP" | sed -n 's/.* src \([0-9.]*\).*/\1/p')
van_tay=$(openssl x509 -in khoa/cong-gmp.crt -outform der | sha256sum | cut -d' ' -f1)
cat <<XONG

XONG. Chép các dòng dưới vào EveSystem, mục Bảo mật > Quét lỗ hổng > Nối Greenbone.
  IP:            $ip_nay
  Cổng:          9390
  Vân tay:       $van_tay
  Tài khoản:     evesystem
  Mật khẩu:      $eve

Mật khẩu của tài khoản admin trên trang Greenbone, cất vào trình quản lý mật khẩu:
  $admin

Hai mật khẩu này chỉ hiện một lần, chạy lại bộ cài thì đổi mật khẩu mới.
Greenbone còn nạp dữ liệu lỗ hổng, lần đầu có thể mất vài giờ. EveSystem báo khi dùng được.
XONG
