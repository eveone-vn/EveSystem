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

LOGIN=https://eve.internal/dang-nhap
page "$LOGIN" | grep -q "<h1>Đăng nhập</h1>" || fail "trang đăng nhập"
[[ "$(page -o /dev/null -w '%{http_code}' https://eve.internal/)" == 302 ]] || fail "trang chủ phải đòi đăng nhập"
ok "trang đăng nhập qua HTTPS, chưa đăng nhập thì không xem được trang chủ"
worker_ok() { [[ "$(sql eve_app "$DB_APP_PASSWORD" "SELECT count(*) FROM core_jobrun WHERE name = 'bo-chay-nen' AND last_success_at > now() - interval '15 minutes'")" == 1 ]]; }
for _ in $(seq 20); do worker_ok && break; sleep 1; done
worker_ok || fail "bộ chạy nền"
ok "bộ chạy nền"
password="$(openssl rand -hex 16)"
printf '%s\n%s\n' "$password" "$password" | dc exec -T web python manage.py tao_tai_khoan trung 2> /dev/null | grep -q "Đã tạo" || fail "tạo tài khoản"
ok "tạo tài khoản bằng lệnh trên VM"
css="$(page "$LOGIN" | grep -o '/static/css/[^"]*')"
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
for change in "UPDATE audit_auditevent SET summary = ''" "DELETE FROM audit_auditevent" "TRUNCATE audit_auditevent"; do
  if sql eve_app "$DB_APP_PASSWORD" "$change" 2> /dev/null; then fail "eve_app sửa được nhật ký kiểm toán"; fi
  if sql eve_owner "$DB_OWNER_PASSWORD" "$change" 2> /dev/null; then fail "trigger không chặn sửa nhật ký kiểm toán"; fi
done
[[ "$(sql eve_app "$DB_APP_PASSWORD" "SELECT count(*) FROM audit_auditevent WHERE action = 'create'")" == 1 ]] || fail "nhật ký kiểm toán thiếu dòng tạo tài khoản"
if sql eve_backup "$DB_BACKUP_PASSWORD" "DELETE FROM core_jobrun" 2> /dev/null; then fail "eve_backup xoá được dữ liệu"; fi
ok "tài khoản cơ sở dữ liệu đúng quyền, nhật ký kiểm toán không sửa được"

if dc exec -T backup eve-backup chay > /dev/null 2>&1; then fail "backup chạy khi chưa có kho"; fi
dc exec -T backup eve-backup khoi-tao > /dev/null
dc exec -T backup eve-backup chay
dc exec -T backup bash -c 'restic --no-cache dump --tag du-lieu latest evesystem.dump | pg_restore --list | grep -q core_jobrun' || fail "đọc lại bản backup"
[[ -z "$(grep -rl core_jobrun "$WORK/kho" || true)" ]] || fail "bản backup chưa mã hoá"
ok "backup có mã hoá, đọc lại được"

dc restart --timeout 20 > /dev/null 2>&1
for _ in $(seq 40); do page "$LOGIN" | grep -q "<h1>Đăng nhập</h1>" && break; sleep 1; done
page "$LOGIN" | grep -q "<h1>Đăng nhập</h1>" || fail "khởi động lại"
ok "chạy lại bình thường sau khi khởi động lại"
