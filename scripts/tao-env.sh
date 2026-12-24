#!/usr/bin/env bash
# Tạo file .env với mật khẩu ngẫu nhiên.
# Dùng: scripts/tao-env.sh <tên miền nội bộ hoặc IP của VM>
set -euo pipefail
cd "$(dirname "$0")/.."

host="${1:-}"
if [[ ! "$host" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]]; then
  echo "Dùng: scripts/tao-env.sh <tên miền nội bộ hoặc IP>, ví dụ eve.internal" >&2
  exit 2
fi
if [[ -e .env ]]; then
  echo "Đã có file .env. Không ghi đè vì sẽ mất mật khẩu cơ sở dữ liệu, mật khẩu backup." >&2
  exit 1
fi

umask 077
secret() { openssl rand -hex 32; }
{
  echo "EVE_HOST=$host"
  echo "EVE_BIND_IP=0.0.0.0"
  echo "EVE_BACKUP_DIR=./backup"
  echo "EVE_UID=$(id -u)"
  echo "EVE_GID=$(id -g)"
  for name in DJANGO_SECRET_KEY DB_SUPERUSER_PASSWORD DB_OWNER_PASSWORD DB_APP_PASSWORD DB_BACKUP_PASSWORD RESTIC_PASSWORD; do
    echo "$name=$(secret)"
  done
} > .env.tmp
mv .env.tmp .env
scripts/khoa-kho.sh tao > /dev/null
mkdir -p backup
echo "Đã tạo file .env cho $host. Chỉ tài khoản hiện tại đọc được file này."
echo "Chạy scripts/khoa-kho.sh hien để cất khoá mở kho mật khẩu ở ngoài VM."
