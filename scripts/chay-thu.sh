#!/usr/bin/env bash
# Dựng cả hệ thống với dữ liệu tạm rồi kiểm tra từ ngoài vào. Xong thì xoá sạch.
# Dùng cổng 80, 443 của 127.0.0.1 nên không chạy trên VM đang có EveSystem thật.
set -euo pipefail
cd "$(dirname "$0")/.."

WORK="$(mktemp -d)"
FILES=(-f compose.yaml)
[[ -n "${EVE_COMPOSE_EXTRA:-}" ]] && FILES+=(-f "$EVE_COMPOSE_EXTRA")
dc() { docker compose -p evesystem-thu --env-file "$WORK/env" "${FILES[@]}" "$@"; }
finish() {
  local code=$?
  (( code )) && { dc ps -a; dc logs --tail 40; }
  dc down -v --timeout 5 > /dev/null 2>&1 || true
  rm -rf "$WORK"
  exit "$code"
}
trap finish EXIT

ok() { echo "ĐẠT  $1"; }
fail() { echo "KHÔNG ĐẠT  $1" >&2; exit 1; }
sql() { dc exec -T -e PGPASSWORD="$2" postgres psql -h 127.0.0.1 -U "$1" -d evesystem -v ON_ERROR_STOP=1 -qtAc "$3"; }
page() { curl -sk --noproxy '*' --max-time 10 --resolve "eve.internal:443:127.0.0.1" --resolve "eve.internal:80:127.0.0.1" "$@"; }

{
  echo "EVE_HOST=eve.internal"; echo "EVE_BIND_IP=127.0.0.1"; echo "EVE_BACKUP_DIR=$WORK/kho"
  echo "EVE_UID=$(id -u)"; echo "EVE_GID=$(id -g)"
  for name in DJANGO_SECRET_KEY DB_SUPERUSER_PASSWORD DB_OWNER_PASSWORD DB_APP_PASSWORD DB_BACKUP_PASSWORD RESTIC_PASSWORD; do
    echo "$name=$(openssl rand -hex 32)"
  done
} > "$WORK/env"
mkdir "$WORK/kho"
# shellcheck disable=SC1091
source "$WORK/env"

dc up -d --build --wait --wait-timeout 180 --quiet-pull
ok "các container khởi động"

for _ in $(seq 20); do page https://eve.internal/ | grep -q "đang chạy tốt" && break; sleep 1; done
page https://eve.internal/ | grep -q "đang chạy tốt" || fail "trang chủ"
ok "trang chủ qua HTTPS, cơ sở dữ liệu, bộ chạy nền"
css="$(page https://eve.internal/ | grep -o '/static/css/[^"]*')"
[[ "$(page -o /dev/null -w '%{http_code}' "https://eve.internal$css")" == 200 ]] || fail "file giao diện"
ok "file giao diện"
[[ "$(page -o /dev/null -w '%{http_code}' http://eve.internal/)" == 308 ]] || fail "chuyển HTTP sang HTTPS"
ok "HTTP tự chuyển sang HTTPS"
[[ "$(page -o /dev/null -w '%{http_code}' https://eve.internal/healthz)" == 404 ]] || fail "chặn healthz"
ok "địa chỉ kiểm tra nội bộ bị chặn từ ngoài"
[[ "$(docker ps --filter label=com.docker.compose.project=evesystem-thu --format '{{.Names}} {{.Ports}}' | grep -- '->' | cut -d' ' -f1)" == evesystem-thu-caddy-1 ]] || fail "có container khác mở cổng"
ok "chỉ caddy mở cổng"

sql eve_app "$DB_APP_PASSWORD" "SELECT count(*) FROM core_jobrun" > /dev/null
if sql eve_app "$DB_APP_PASSWORD" "CREATE TABLE thu(x int)" 2> /dev/null; then fail "eve_app tạo được bảng"; fi
if sql eve_backup "$DB_BACKUP_PASSWORD" "DELETE FROM core_jobrun" 2> /dev/null; then fail "eve_backup xoá được dữ liệu"; fi
ok "tài khoản cơ sở dữ liệu đúng quyền"

if dc exec -T backup eve-backup chay > /dev/null 2>&1; then fail "backup chạy khi chưa có kho"; fi
dc exec -T backup eve-backup khoi-tao > /dev/null
dc exec -T backup eve-backup chay
dc exec -T backup bash -c 'restic --no-cache dump --tag du-lieu latest evesystem.dump | pg_restore --list | grep -q core_jobrun' || fail "đọc lại bản backup"
[[ -z "$(grep -rl core_jobrun "$WORK/kho" || true)" ]] || fail "bản backup chưa mã hoá"
ok "backup có mã hoá, đọc lại được"

dc restart --timeout 20 > /dev/null 2>&1
for _ in $(seq 40); do page https://eve.internal/ | grep -q "đang chạy tốt" && break; sleep 1; done
page https://eve.internal/ | grep -q "đang chạy tốt" || fail "khởi động lại"
ok "chạy lại bình thường sau khi khởi động lại"
