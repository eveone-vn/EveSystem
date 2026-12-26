#!/usr/bin/env bash
# Dựng cả hệ thống với dữ liệu tạm rồi kiểm tra từ ngoài vào. Xong thì xoá sạch.
# Dùng cổng 80, 443 của 127.0.0.1 nên không chạy trên VM đang có EveSystem thật.
set -euo pipefail
cd "$(dirname "$0")/.."

WORK="$(mktemp -d)"
FILES=(-f compose.yaml -f scripts/gia-lap/internet.yaml -f scripts/gia-lap/google.yaml)
# Container chép ra Google Drive không nhận tài khoản root. Chạy bằng root thì dùng tài khoản 1000 như trên VM.
OWNER="$(id -u):$(id -g)"
[[ "$OWNER" == 0:* ]] && OWNER=1000:1000
[[ -n "${EVE_COMPOSE_EXTRA:-}" ]] && FILES+=(-f "$EVE_COMPOSE_EXTRA")
PROJECT=evesystem-thu ENV="$WORK/env" IP=127.0.0.1
dc() { docker compose -p "$PROJECT" --env-file "$ENV" "${FILES[@]}" "$@"; }
finish() {
  local code=$?
  (( code )) && { dc ps -a; dc logs --tail 40; }
  docker ps -aq --filter label=evesystem-gia-lap | xargs -r docker rm -f > /dev/null
  for PROJECT in evesystem-thu evesystem-thu-moi evesystem-thu-thu-khoi-phuc; do
    dc down -v --timeout 5 > /dev/null 2>&1 &
  done
  wait
  rm -rf "$WORK"
  exit "$code"
}
trap finish EXIT

ok() { echo "ĐẠT  $1 (${SECONDS}s)"; }
fail() { echo "KHÔNG ĐẠT  $1" >&2; exit 1; }
sql() { dc exec -T -e PGPASSWORD="$2" postgres psql -h 127.0.0.1 -U "$1" -d evesystem -v ON_ERROR_STOP=1 -qtAc "$3"; }
page() { curl -sk --noproxy '*' --max-time 10 --resolve "eve.internal:443:$IP" --resolve "eve.internal:80:$IP" "$@"; }

# Bật cả container Claude Code vì trên VM có thể bật. Không có tài khoản thật nên chỉ thử tới bước lấy link.
export COMPOSE_PROFILES=claude-code
new_env() { # $1: thư mục kho backup, $2: mật khẩu của kho
  {
    # Hai hệ thống chạy cùng lúc trên máy thử thì mỗi bên một dải.
    [[ "$PROJECT" != *-moi ]] || echo "EVE_SUBNET=198.18.1"
    echo "EVE_HOST=eve.internal"; echo "EVE_BIND_IP=$IP"; echo "EVE_BACKUP_DIR=$1"
    echo "EVE_UID=${OWNER%:*}"; echo "EVE_GID=${OWNER#*:}"; echo "RESTIC_PASSWORD=$2"
    for name in DJANGO_SECRET_KEY DB_SUPERUSER_PASSWORD DB_OWNER_PASSWORD DB_APP_PASSWORD DB_BACKUP_PASSWORD; do
      echo "$name=$(openssl rand -hex 32)"
    done
  } > "$ENV"
  EVE_ENV_FILE="$ENV" scripts/khoa-kho.sh tao > /dev/null
  # shellcheck disable=SC1090
  source "$ENV"
}
new_env "$WORK/kho" "$(openssl rand -hex 32)"
mkdir "$WORK/kho" && chown "$OWNER" "$WORK/kho"

# Bản thật đọc mỗi 60 giây, ổ đĩa 5 phút. Rút ngắn để khỏi chờ, phần còn lại của cấu hình giữ nguyên.
mkdir "$WORK/prometheus"
# EveSystem ghi chu kỳ riêng cho từng thiết bị vào danh sách, nên phải đè cả chỗ đó.
fast='      - {target_label: __scrape_interval__, replacement: 10s}\n      - {target_label: __scrape_timeout__, replacement: 10s}'
sed -E "s/(scrape_interval|scrape_timeout): (60s|30s|5m)/\1: 10s/; s/^    relabel_configs:( &.*)?\$/&\n$fast/" docker/prometheus/prometheus.yml > "$WORK/prometheus/prometheus.yml"
sed 's/interval: 60s/interval: 10s/; s/\[3m\]/[30s]/g' docker/prometheus/rules.yml > "$WORK/prometheus/rules.yml"
cat > "$WORK/nhanh.yaml" <<EOF
services:
  prometheus:
    volumes:
      - $WORK/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro
      - $WORK/prometheus/rules.yml:/etc/prometheus/rules.yml:ro
EOF
chmod a+rx "$WORK" "$WORK/prometheus" && chmod a+r "$WORK"/prometheus/*
FILES+=(-f "$WORK/nhanh.yaml")

dc up -d --build --wait --wait-timeout 180 --quiet-pull
ok "các container khởi động"

LOGIN=https://eve.internal/dang-nhap
page "$LOGIN" | grep "<h1>Đăng nhập</h1>" > /dev/null || fail "trang đăng nhập"
[[ "$(page -o /dev/null -w '%{http_code}' https://eve.internal/)" == 302 ]] || fail "trang chủ phải đòi đăng nhập"
ok "trang đăng nhập qua HTTPS, chưa đăng nhập thì không xem được trang chủ"
worker_ok() { [[ "$(sql eve_app "$DB_APP_PASSWORD" "SELECT count(*) FROM core_jobrun WHERE name = 'bo-chay-nen' AND last_success_at > now() - interval '15 minutes'")" == 1 ]]; }
for _ in $(seq 20); do worker_ok && break; sleep 1; done
worker_ok || fail "bộ chạy nền"
ok "bộ chạy nền"
password="$(openssl rand -hex 16)"
printf '%s\n%s\n' "$password" "$password" | dc exec -T web python manage.py tao_tai_khoan trung 2> /dev/null | grep "Đã tạo" > /dev/null || fail "tạo tài khoản"
ok "tạo tài khoản bằng lệnh trên VM"
css_files="$(page "$LOGIN" | grep -o '/static/css/[^"]*')" || fail "trang đăng nhập không có file giao diện"
for css in $css_files; do
  [[ "$(page -o /dev/null -w '%{http_code}' "https://eve.internal$css")" == 200 ]] || fail "file giao diện $css"
done
ok "file giao diện"
[[ "$(page -o /dev/null -w '%{http_code}' http://eve.internal/)" == 308 ]] || fail "chuyển HTTP sang HTTPS"
ok "HTTP tự chuyển sang HTTPS"
[[ "$(page -o /dev/null -w '%{http_code}' https://eve.internal/healthz)" == 404 ]] || fail "chặn healthz"
ok "địa chỉ kiểm tra nội bộ bị chặn từ ngoài"
page https://eve.internal/chung-chi.crt > "$WORK/goc.crt"
dc exec -T caddy cat /data/caddy/pki/authorities/local/root.crt | cmp - "$WORK/goc.crt" || fail "tải chứng chỉ gốc"
curl -s --noproxy '*' --cacert "$WORK/goc.crt" --resolve "eve.internal:443:$IP" -o /dev/null "$LOGIN" || fail "chứng chỉ gốc không khớp trang web"
for path in /chung-chi.crt/../root.key /chung-chi.crt/root.key /root.key /chung-chi.crt/; do
  if page --path-as-is "https://eve.internal$path" | grep "PRIVATE" > /dev/null; then fail "lộ khoá riêng của chứng chỉ gốc qua $path"; fi
done
ok "tải được chứng chỉ gốc, không tải được khoá riêng"
for scheme in http https; do
  if page -o /dev/null -H "Host: la.example" "$scheme://eve.internal/"; then fail "trả lời cho tên máy lạ qua $scheme"; fi
done
ok "gọi bằng tên máy lạ thì bị ngắt"
[[ "$(docker ps --filter label=com.docker.compose.project=evesystem-thu --format '{{.Names}} {{.Ports}}' | grep -- '->' | cut -d' ' -f1 | sort | xargs)" == "evesystem-thu-caddy-1 evesystem-thu-nhat-ky-1" ]] || fail "có container khác mở cổng"
ok "chỉ caddy, nhat-ky mở cổng"
no_limit="$(dc ps -q | xargs docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}} {{.HostConfig.Memory}} {{.HostConfig.PidsLimit}}' \
  | grep -vE -- '-gia | [1-9][0-9]* [1-9][0-9]*$' || true)"
[[ -z "$no_limit" ]] || fail "container chưa giới hạn RAM, số tiến trình: $no_limit"
ok "mọi container có giới hạn RAM, số tiến trình"

echo "<187>Dec 24 10:00:00 SW-THU link: UDP-thu ether5 down" > "/dev/udp/$IP/514"
printf '<187>Dec 24 10:00:00 SW-THU link: TCP-thu ether6 down\n' > "/dev/tcp/$IP/514"
logs() { dc exec -T web python -c "import sys, urllib.request as u; print(u.urlopen('http://nhat-ky:9428/' + sys.argv[1], sys.argv[2].encode(), 5).read().decode())" "$@" 2> /dev/null; }
found=""
for _ in {1..20}; do
  found="$(logs select/logsql/query 'query=_time:5m "SW-THU" or hostname:"SW-THU"' || true)"
  [[ "$found" == *UDP-thu* && "$found" == *TCP-thu* ]] && break
  sleep 1
done
[[ "$found" == *UDP-thu* && "$found" == *TCP-thu* ]] || fail "nhật ký thiết bị: $found"
[[ "$found" == *'"remote_ip"'* ]] || fail "nhật ký không có địa chỉ gửi"
found_log="$found"
if logs insert/jsonline '{"_msg":"gia"}'; then fail "ghi được nhật ký qua HTTP"; fi
if logs delete/run_task 'filter=*'; then fail "xoá được nhật ký qua HTTP"; fi
if curl -s --noproxy '*' --max-time 3 "http://$IP:9428/health" > /dev/null; then fail "cổng tra cứu nhật ký mở ra ngoài"; fi
if dc exec -T cong python -c "import socket; socket.create_connection(('nhat-ky', 9428), 3)" 2> /dev/null; then fail "cong hỏi được kho nhật ký"; fi
web_ip="$(docker inspect "$(dc ps -q web)" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_tra-nhat-ky\").IPAddress}}")"
[[ -n "$web_ip" ]] || fail "không đọc được địa chỉ của web"
if dc exec -T nhat-ky wget -T 3 -qO /dev/null "http://$web_ip:8000/"; then fail "kho nhật ký tự mở được kết nối ra"; fi
ok "nhật ký thiết bị: nhận UDP, TCP, chỉ web tra cứu được, không ghi, xoá qua HTTP được, kho không tự gọi ra"

sql eve_app "$DB_APP_PASSWORD" "SELECT count(*) FROM core_jobrun" > /dev/null
if sql eve_app "$DB_APP_PASSWORD" "CREATE TABLE thu(x int)" 2> /dev/null; then fail "eve_app tạo được bảng"; fi
for change in "UPDATE audit_auditevent SET summary = ''" "DELETE FROM audit_auditevent" "TRUNCATE audit_auditevent"; do
  if sql eve_app "$DB_APP_PASSWORD" "$change" 2> /dev/null; then fail "eve_app sửa được nhật ký kiểm toán"; fi
  if sql eve_owner "$DB_OWNER_PASSWORD" "$change" 2> /dev/null; then fail "trigger không chặn sửa nhật ký kiểm toán"; fi
done
[[ "$(sql eve_app "$DB_APP_PASSWORD" "SELECT count(*) FROM audit_auditevent WHERE action = 'create' AND object_type = 'người dùng'")" == 1 ]] || fail "nhật ký kiểm toán thiếu dòng tạo tài khoản"
if sql eve_backup "$DB_BACKUP_PASSWORD" "DELETE FROM core_jobrun" 2> /dev/null; then fail "eve_backup xoá được dữ liệu"; fi
if sql eve_backup "$DB_BACKUP_PASSWORD" "SELECT 1 FROM pg_authid" 2> /dev/null; then fail "eve_backup đọc được mật khẩu băm của cơ sở dữ liệu"; fi
sql eve_run "$DB_RUN_PASSWORD" "SELECT count(*) FROM runs_run" > /dev/null || fail "eve_run không đăng nhập được"
if sql eve_run "$DB_RUN_PASSWORD" "SELECT 1 FROM otp_static_statictoken" 2> /dev/null; then fail "eve_run đọc được mã dự phòng MFA"; fi
if sql eve_run "$DB_RUN_PASSWORD" "UPDATE playbooks_playbook SET name = ''" 2> /dev/null; then fail "eve_run sửa được kịch bản"; fi
if sql eve_app "$DB_APP_PASSWORD" "UPDATE directory_controller SET mark = ''" 2> /dev/null; then fail "eve_app sửa được cách vào Domain Controller"; fi
if sql eve_app "$DB_APP_PASSWORD" "UPDATE runs_run SET state = 'done'" 2> /dev/null; then fail "eve_app sửa được kết quả chạy lệnh"; fi
for role in RUN CONG DOC THEO_DOI CHEP NEN CANH_BAO GUI_TIN TRO_LY; do
  name="eve_${role,,}" secret="DB_${role}_PASSWORD"
  sql "$name" "${!secret}" "SELECT count(*) FROM alerts_message WHERE false" > /dev/null 2>&1 || sql "$name" "${!secret}" "SELECT count(*) FROM rescue_place" > /dev/null 2>&1 \
    || sql "$name" "${!secret}" "SELECT count(*) FROM runs_run" > /dev/null || fail "$name không đăng nhập được"
  for change in "UPDATE public.accounts_user SET is_superuser = true" "INSERT INTO public.django_session VALUES ('la', '', now())" \
    "UPDATE otp_totp_totpdevice SET key = ''" "SELECT 1 FROM otp_static_statictoken" "CREATE TABLE thu(x int)"; do
    if sql "$name" "${!secret}" "$change" 2> /dev/null; then fail "$name làm được: $change"; fi
  done
  [[ "$name" == eve_cong ]] && continue
  if sql "$name" "${!secret}" "SELECT session_key FROM public.django_session" 2> /dev/null; then fail "$name đọc được mã phiên đăng nhập"; fi
  if sql "$name" "${!secret}" "SELECT password FROM public.accounts_user" 2> /dev/null; then fail "$name đọc được mật khẩu băm"; fi
done
for service in doc-cau-hinh theo-doi chay-lenh chep-nas chep-drive worker canh-bao gui-tin tro-ly; do
  if dc exec -T "$service" sh -c 'tr "\0" "\n" < /proc/1/environ; env' | grep -E "^(DJANGO_SECRET_KEY|DB_(APP|OWNER|SUPERUSER)_PASSWORD)=" > /dev/null; then fail "$service giữ khoá ký phiên đăng nhập"; fi
done
ok "tài khoản cơ sở dữ liệu đúng quyền, container nền không có khoá ký phiên, nhật ký kiểm toán không sửa được"

# Thiết bị SNMP, agent Windows, agent Linux giả lập. Khai báo sớm để có số liệu lúc đối chiếu ở cuối.
fake() { # $1: tên, phần còn lại: lệnh
  local name="$1"; shift
  docker run -d --label evesystem-gia-lap --name "$PROJECT-gia-$name" --network "${PROJECT}_ra-lan" \
    -v "$PWD/scripts/gia-lap:/gia-lap:ro" -v "$WORK/agent:/agent" --entrypoint "" "evesystem-app:${EVE_TAG:-dev}" "$@" > /dev/null
  addresses+=" $name=$(docker inspect "$PROJECT-gia-$name" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_ra-lan\").IPAddress}}")"
}
addresses="" fakes=(mikrotik fortigate esxi synology windows cisco cisco-sb ruijie unifi aruba-ap aruba-s aruba-cx idrac ups)
mkdir "$WORK/agent"
for name in "${fakes[@]}"; do fake "$name" python /gia-lap/snmp.py "/gia-lap/$name.txt"; done
for system in windows linux; do
  mkdir "$WORK/agent/$system"
  fake "$system-agent" sh -c "until [ -f /agent/$system/san-sang ]; do sleep 1; done; cd /agent/$system; exec python /gia-lap/agent.py . $system"
done
dc exec -T -e DIA_CHI="$addresses" web python manage.py shell -v 0 -c "$(cat scripts/gia-lap/khai-bao.py)"
dc exec -T web cat /tmp/windows-agent/bo-cai > "$WORK/agent.zip"
python3 -m zipfile -e "$WORK/agent.zip" "$WORK/agent/windows"
dc exec -T web cat /tmp/linux-agent/bo-cai | tar -xzf - --strip-components 1 -C "$WORK/agent/linux"
chmod -R a+rX "$WORK/agent" && touch "$WORK/agent/"{windows,linux}/san-sang

if dc exec -T backup eve-backup chay > /dev/null 2>&1; then fail "backup chạy khi chưa có kho"; fi
dc exec -T backup eve-backup khoi-tao > /dev/null
shell() { dc exec -T web python manage.py shell -v 0 -c "$1"; }
# Quét lỗ hổng: hai máy yếu giống nhau, một máy nằm trong danh sách loại trừ. Người nghe ghi mọi địa chỉ mà bo-quet gửi tới.
on_scan_net() { docker inspect "$1" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_ra-quet\").IPAddress}}"; }
for name in yeu loai-tru; do
  docker run -d --label evesystem-gia-lap --name "$PROJECT-gia-$name" --network "${PROJECT}_ra-quet" --user 0 \
    -v "$PWD/scripts/gia-lap:/gia-lap:ro" --entrypoint "" "evesystem-app:${EVE_TAG:-dev}" python /gia-lap/may-yeu.py > /dev/null
done
docker run -d --label evesystem-gia-lap --name "$PROJECT-gia-nghe" --network "container:$(dc ps -q bo-quet)" --user 0 --cap-add NET_RAW \
  -v "$PWD/scripts/gia-lap:/gia-lap:ro" --entrypoint "" "evesystem-app:${EVE_TAG:-dev}" python /gia-lap/nghe-goi-tin.py > /dev/null
weak_ip="$(on_scan_net "$PROJECT-gia-yeu")" spared_ip="$(on_scan_net "$PROJECT-gia-loai-tru")"
for _ in $(seq 10); do docker logs "$PROJECT-gia-nghe" 2> /dev/null | grep san-sang > /dev/null && break; sleep 1; done
# Quét sâu: Greenbone giả nói đúng khuôn của bản thật, không gửi gói tin nào. Bản thật nặng 3 GB nên thử riêng.
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=thu -days 2 -keyout "$WORK/gmp.key" -out "$WORK/gmp.crt" 2> /dev/null
docker run -d --label evesystem-gia-lap --name "$PROJECT-gia-greenbone" --network "${PROJECT}_ra-quet" --user 0 \
  -v "$PWD/bo-quet/scanner/tests/fake_greenbone.py:/gia.py:ro" -v "$WORK/gmp.crt:/gmp.crt:ro" -v "$WORK/gmp.key:/gmp.key:ro" \
  --entrypoint "" "evesystem-app:${EVE_TAG:-dev}" python /gia.py /gmp.crt /gmp.key mat-khau-gmp > /dev/null
gmp_ip="$(on_scan_net "$PROJECT-gia-greenbone")" gmp_mark="$(openssl x509 -in "$WORK/gmp.crt" -outform der | sha256sum | cut -d' ' -f1)"
dc exec -T -e YEU="$weak_ip" -e LOAI_TRU="$spared_ip" -e GMP_IP="$gmp_ip" -e GMP_MARK="$gmp_mark" web python manage.py shell -v 0 -c "$(cat scripts/gia-lap/khai-bao-quet.py)"

prometheus_ip="$(docker inspect "$(dc ps -q prometheus)" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_ra-lan\").IPAddress}}")"
snmp_password="$(openssl rand -hex 16)" device_password="$(openssl rand -hex 16)"
shell "
from io import BytesIO
from PIL import Image
from accounts.models import User
from inventory.models import Device, Site
from monitor.models import Monitor, SnmpAccount
from work import photos
from work.models import Task
site = Site.objects.get(name='Trụ sở')
fw = Device.objects.create(name='FW-THU', kind='firewall', site=site, mgmt_ip='$prometheus_ip')
off = Device.objects.create(name='SW-TAT', kind='switch', site=site, mgmt_ip='${prometheus_ip%.*}.250')
snmp = SnmpAccount(name='SNMP-THU', username='eve')
for name in ('auth', 'priv'): snmp.set_secret(name, '$snmp_password')
snmp.save()
from connect.models import DeviceAccount
from vault.client import vault
account = DeviceAccount.objects.create(device=fw, purpose='admin', username='eve')
vault().put(account.path('password'), '$device_password')
Monitor.objects.create(device=fw, method='snmp3', account=snmp)
Monitor.objects.create(device=off, method='ping')
task = Task.objects.create(title='Việc có ảnh', kind='check', device=fw, site=site, assignee=User.objects.get())
out = BytesIO(); Image.new('RGB', (900, 600), 'red').save(out, 'JPEG'); out.size = out.tell(); out.seek(0)
photos.store(task.photos, photos.clean_all([out]))
task.close(task.assignee)"

# Kho mật khẩu: mỗi container đúng quyền của mình, trang web không đọc được mật khẩu nào.
for name in canh-bao chay-lenh chep-drive chep-nas cong doc-cau-hinh web; do
  [[ "$(dc exec -T "$name" python manage.py shell -v 0 -c "$(cat scripts/gia-lap/quyen-kho.py)")" == DUNG ]] || fail "quyền của $name trong kho mật khẩu"
done
device_secret() { dc exec -T cong python manage.py shell -v 0 -c "from connect.models import DeviceAccount; print(DeviceAccount.objects.get().secret('password'))"; }
[[ "$(device_secret)" == "$device_password" ]] || fail "đọc mật khẩu thiết bị trong kho"
[[ "$(page -o /dev/null -w '%{http_code} %{redirect_url}' https://eve.internal/cong/snmp/00000000-0000-0000-0000-000000000000/xem)" == "302 https://eve.internal/dang-nhap"* ]] || fail "cổng kết nối phải đòi đăng nhập"
# Trang ở máy chủ khác mở WebSocket thì bị từ chối, kể cả khi trình duyệt đã đăng nhập.
[[ "$(page --http1.1 -o /dev/null -w '%{http_code}' -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: '"$(openssl rand -base64 16)" -H 'Origin: https://xau.example' https://eve.internal/cong/phien/00000000-0000-0000-0000-000000000000/noi)" == 403 ]] || fail "WebSocket nhận trang ở máy chủ khác"
in_gateway() { dc exec -T cong python manage.py shell -v 0 -c "from connect import recording; from connect.models import Session; $1"; }
# Trang web lập phiên, cong chỉ ghi vào phiên có sẵn.
shell "
from accounts.models import User; from connect.models import DeviceAccount, Session
account = DeviceAccount.objects.get()
Session.objects.create(device=account.device, account=account, username='eve', user=User.objects.get(), reason='dinh-ky', has_recording=True)"
in_gateway "
session = Session.objects.get()
writer = recording.Writer(session, 80, 24); writer.write(b'noi-dung-phien-thu'); writer.close()"
recorded() { in_gateway "print(*(data.decode() for kind, _, data in recording.read(Session.objects.get()) if kind == b'o'))"; }
[[ "$(recorded)" == noi-dung-phien-thu ]] || fail "đọc lại bản ghi phiên"
if dc exec -T cong grep -rq noi-dung-phien-thu /srv/cong; then fail "bản ghi phiên chưa mã hoá"; fi
# Màn hình Remote Desktop đòi mã một lần, file IronRDP phải tải được đúng kiểu.
[[ "$(page -o /dev/null -w '%{http_code} %{content_type}' https://eve.internal/static/js/iron-remote-desktop-rdp-0.9.0.js)" == "200 text/javascript"* ]] || fail "file IronRDP"
ok "WebSocket chỉ nhận đúng trang, bản ghi phiên có mã hoá"

# Cấu hình thiết bị: file mã hoá, trang web không mở được, đi cùng backup.
in_reader() { dc exec -T doc-cau-hinh python manage.py shell -v 0 -c "from configs import files, runner; from configs.models import ConfigCopy; from inventory.models import Device; $1"; }
in_reader "runner.keep(Device.objects.get(name='FW-THU'), b'hostname FW-THU\nsnmp-server community cau-hinh-thu\n')"
config() { in_reader "print(files.read(ConfigCopy.objects.get()).decode().split()[-1])"; }
[[ "$(config)" == cau-hinh-thu ]] || fail "đọc lại bản cấu hình"
if dc exec -T doc-cau-hinh grep -rq cau-hinh-thu /srv/cong; then fail "bản cấu hình chưa mã hoá"; fi
if dc exec -T web sh -c 'ls /srv/cong/cau-hinh/*' > /dev/null 2>&1; then fail "trang web thấy file cấu hình"; fi
ok "bản cấu hình có mã hoá, trang web không mở được"

# Kiểm tra cấu hình chạy trong doc-cau-hinh, trang web chỉ thấy kết quả đã che bí mật.
in_reader "from hardening.check import check; check(Device.objects.get(name='FW-THU'), 'cisco_ios', 'hostname FW-THU\nsnmp-server community public RO\nenable password Kho-Lua-77\n')"
checked=$(dc exec -T web python manage.py shell -v 0 -c "from hardening.models import Check; from security.models import Finding; row = Check.objects.get(); print(row.count('chua-dat'), Finding.objects.filter(source='config').count(), row.results)")
[[ "$checked" == [1-9]* && "$checked" == *"enable password"* ]] || fail "kết quả kiểm tra cấu hình"
[[ "$checked" != *Kho-Lua-77* ]] || fail "kết quả kiểm tra cấu hình lộ mật khẩu"
ok "kiểm tra cấu hình ra kết quả, không lộ mật khẩu"
key_check() { EVE_ENV_FILE="$ENV" scripts/khoa-kho.sh kiem-tra <<< "$1" 2> /dev/null; }
[[ "$(key_check "$(fold -w 4 <<< "${BAO_SEAL_KEY^^}" | paste -sd ' ')")" == "ĐÚNG"* ]] || fail "lệnh kiểm tra bản cất khoá mở kho"
if key_check "$(openssl rand -hex 32)" > /dev/null; then fail "nhận khoá mở kho sai"; fi
ok "kho mật khẩu tự mở, mỗi container đúng quyền"

dc exec -T backup eve-backup chay
dc exec -T backup bash -c 'restic --no-cache dump --tag du-lieu latest evesystem.dump | pg_restore --list | grep -q core_jobrun' || fail "đọc lại bản backup"
[[ -z "$(grep -rl core_jobrun "$WORK/kho" || true)" ]] || fail "bản backup chưa mã hoá"
read -r _ _ _ secrets _ < <(dc exec -T backup eve-backup chon "")
dc exec -T backup eve-backup xuat-kho "$secrets" > "$WORK/kho.snap"
gunzip -c "$WORK/kho.snap" > "$WORK/kho.tho"
for value in "$device_password" "$BAO_SEAL_KEY" "$BAO_WEB_SECRET"; do
  if grep -aqF "$value" "$WORK/kho.snap" "$WORK/kho.tho"; then fail "bản chụp kho có mật khẩu chưa mã hoá"; fi
done
ok "backup có mã hoá, đọc lại được"

state() { shell "from core.backup import status; print(status().label)"; }
[[ "$(state)" == "Thành công" ]] || fail "trang web đọc trạng thái backup"
sleep 1; shell "from core.backup import request_backup; request_backup()"
for _ in $(seq 40); do sleep 0.5; [[ "$(dc logs backup)" == *"theo yêu cầu"*"Backup xong"* ]] && break; done
[[ "$(state)" == "Thành công" && "$(dc logs backup)" == *"theo yêu cầu"*"Backup xong"* ]] || fail "nút Backup ngay"
ok "trang web xem được trạng thái, yêu cầu được backup"
# Bản cứu hộ: đóng trong doc-cau-hinh, chép sang Synology giả bằng SFTP, sang Google giả bằng rclone.
rescue_password="$(openssl rand -hex 16)" nas_ip="$(docker inspect "$(dc ps -q synology-gia)" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')"
shell "
from django.utils import timezone
from accounts.models import User
from rescue.models import Place, Rescue
from vault.client import vault
vault().put(Rescue.PASSWORD, '$rescue_password')
setup = Rescue.load(); setup.password_at, setup.password_by = timezone.now(), User.objects.get(); setup.save()
nas = Place.load('nas'); nas.host, nas.username, nas.folder = '$nas_ip', 'eve-backup', '/EveBackup'
vault().put(nas.secret_path, 'Mat-khau-SFTP-1')
drive = Place.load('drive'); drive.client_id = 'ma-ung-dung-thu'
vault().put(drive.secret_path, 'bi-mat-thu')
for place in (nas, drive): place.is_on, place.state = True, 'thu'; place.save()"
place() { shell "from rescue.models import Place; row = Place.load('$1'); print(row.state, bool(row.last_ok), row.error, *row.trips.values_list('error', flat=True)[:1])"; }
until_place() { for _ in $(seq 60); do [[ "$(place "$1")" == $2 ]] && return; sleep 2; done; fail "chép ra $1: $(place "$1")"; }
until_place nas "khoa *"
until_place drive "ma *"
# Người dùng so khoá máy chủ của Synology rồi xác nhận, nhập mã ở trang của Google.
shell "from rescue.models import Place; row = Place.load('nas'); row.key_kind, row.key_text, row.state = row.new_kind, row.new_key, 'thu'; row.save()"
dc exec -T google-gia touch /tmp/da-cho-phep
until_place nas "tot True *"
until_place drive "tot True *"
nas_files() { dc exec -T synology-gia find /home/eve-backup/EveBackup -type f; }
drive_files() { dc exec -T google-gia python -c "import ssl, urllib.request as u; print(u.urlopen('https://127.0.0.1/kiem', context=ssl._create_unverified_context()).read().decode())"; }
# Lần chép đầu có thể xong trước khi bản cứu hộ đóng xong, khi đó lần chép sau mới có file 7z.
for side in nas drive; do
  for _ in $(seq 60); do
    found="$("${side}_files")"
    [[ "$found" == *EveSystem-cuu-ho_*.7z* && "$found" == */config* ]] && continue 2
    sleep 2
  done
  fail "thiếu bản cứu hộ hoặc kho backup ở $side: ${found:0:500}"
done
on_nas="$(nas_files)"
archive="$(grep -m1 '\.7z$' <<< "$on_nas")"
dc exec -T synology-gia cat "$archive" > "$WORK/cuu-ho.7z"
for value in cau-hinh-thu FW-THU; do
  if grep -aqF "$value" "$WORK/cuu-ho.7z"; then fail "bản cứu hộ chưa khoá"; fi
done
opened="$(dc exec -T -e MAT_KHAU="$rescue_password" doc-cau-hinh python -c "
import os, tempfile, pathlib, py7zr
newest = max(pathlib.Path('/srv/cuu-ho').glob('*.7z'))
with tempfile.TemporaryDirectory() as root, py7zr.SevenZipFile(newest, password=os.environ['MAT_KHAU']) as box:
    box.extractall(root)
    print(any(b'cau-hinh-thu' in path.read_bytes() for path in pathlib.Path(root).rglob('*') if path.is_file()))")"
[[ "$opened" == True ]] || fail "mở bản cứu hộ bằng mật khẩu"
if dc logs web cong doc-cau-hinh chep-nas chep-drive openbao postgres 2>&1 | grep -E "$rescue_password|Mat-khau-SFTP-1|bi-mat-thu|MA-GOOGLE-THU" > /dev/null; then fail "lộ mật khẩu cứu hộ, mã của nơi chép trong nhật ký"; fi
ok "bản cứu hộ khoá bằng mật khẩu, chép đủ sang Synology, Google Drive cùng kho backup"

# Có người đăng nhập thẳng vào thiết bị: theo-doi thấy trong nhật ký rồi nhờ doc-cau-hinh backup.
sender="$(grep -o '"remote_ip":"[^"]*"' <<< "$found_log" | head -1 | cut -d'"' -f4)"
shell "
from connect.models import DeviceAccount
from inventory.models import Device, Site
device = Device.objects.create(name='RT-THU', kind='router', site=Site.objects.get(name='Trụ sở'), mgmt_ip='$sender')
DeviceAccount.objects.create(device=device, purpose='backup', username='eve-backup', platform='mikrotik_routeros')"
seen() { shell "from configs.models import ConfigRun; print(ConfigRun.objects.filter(device__name='RT-THU').count())"; }
for _ in $(seq 20); do
  # theo-doi đọc lại danh sách thiết bị mỗi lượt, gửi lại vài lần cho chắc.
  echo "<134>Dec 24 10:00:00 RT-THU system,info,account user anh-trung logged in from 10.0.0.9 via winbox" > "/dev/udp/$IP/514"
  sleep 2
  [[ "$(seen)" == [1-9]* ]] && break
done
[[ "$(seen)" == [1-9]* ]] || fail "theo-doi không thấy lần đăng nhập"
shell "
from configs.models import ConfigRun
from connect.models import DeviceAccount
from inventory.models import Device
device = Device.objects.get(name='RT-THU')
ConfigRun.objects.filter(device=device).delete()
DeviceAccount.objects.filter(device=device).delete()
Device.objects.filter(pk=device.pk).update(is_active=False, mgmt_ip=None)"
ok "đăng nhập thẳng vào thiết bị thì EveSystem tự backup"

kept="$(dc exec -T backup eve-backup truoc-cap-nhat | grep -oE '[0-9a-f]{8}$')" || fail "giữ dữ liệu trước khi cập nhật"
for _ in 1 2; do dc exec -T backup eve-backup chay > /dev/null; done
list="$(dc exec -T backup eve-backup danh-sach)"
[[ "$list" == *"$kept"*"trước khi cập nhật"* ]] || fail "bản giữ trước khi cập nhật bị lượt backup sau xoá"
# restic luôn giữ thêm bản cũ nhất khi chưa đủ số bản.
(( $(grep -vc "trước khi" <<< "$list") <= 2 )) || fail "dọn bớt bản backup trong ngày"
ok "bản giữ trước khi cập nhật còn nguyên sau 2 lượt backup trong ngày"

# Kho backup đã đổi. Lượt chép sau phải giữ lại file bị thay ở da-xoa, dọn phần cũ mà không báo lỗi.
for kind in nas drive; do
  shell "
from django.utils import timezone
from rescue.models import Place
place = Place.load('$kind'); place.asked_at = timezone.now(); place.save()"
  for _ in $(seq 60); do
    again="$(shell "
from rescue.models import Place
place = Place.load('$kind'); trip = place.trips.first()
print(trip.started_at > place.asked_at and (trip.error or bool(trip.done_at)))")"
    [[ "$again" == False ]] || break
    sleep 2
  done
  [[ "$again" == True ]] || fail "chép ra $kind lượt sau: $again"
done
# Không nối vào grep -q: grep thoát sớm thì find bị ngắt giữa chừng, pipefail tính là lỗi (QA-46).
[[ -n "$(dc exec -T synology-gia find /home/eve-backup/EveBackup/da-xoa -type f)" ]] || fail "không giữ file đã bị thay ở nơi chép"
ok "chép lượt sau: file bị thay còn giữ ở nơi chép"

restore() { EVE_PROJECT="$PROJECT" EVE_ENV_FILE="$ENV" scripts/khoi-phuc.sh "$@"; }
names() { shell "from inventory.models import Site; print(*Site.objects.values_list('name', flat=True))"; }
photo_sum() { dc exec -T web sh -c 'cat $(find /srv/media -name "*.jpg") | sha256sum'; }
before="$(photo_sum)"
[[ "$(dc exec -T web sh -c 'find /srv/media -name "*.jpg" | wc -l')" == 1 ]] || fail "chưa có ảnh để thử"

# Như trên VM mới: ổ dữ liệu trống, mật khẩu cơ sở dữ liệu mới, chỉ còn bản sao kho backup, mật khẩu của kho, khoá mở kho.
new_machine() {
  # Không dùng 127.0.0.2: máy kiểm tra của GitHub có sẵn chương trình giữ cổng 443 ở địa chỉ đó (QA-28).
  PROJECT=evesystem-thu-moi ENV="$WORK/env-moi" IP=127.44.0.3
  local old_key="$BAO_SEAL_KEY"
  new_env "$WORK/kho-moi" "$RESTIC_PASSWORD"
  EVE_PROJECT="$PROJECT" EVE_ENV_FILE="$ENV" scripts/khoa-kho.sh nap <<< "$old_key" > /dev/null 2>&1 || fail "nạp khoá mở kho trên máy mới"
  restore --dong-y > "$WORK/moi.log" 2>&1 || {
    cat "$WORK/moi.log"
    # Cổng 443 bị chương trình khác giữ thì ghi lại tên chương trình đó.
    sudo -n ss -tanp 'sport = :443' || true
    fail "khôi phục trên máy mới"
  }
  [[ "$(names)" == "Trụ sở" && "$(photo_sum)" == "$before" ]] || fail "dữ liệu trên máy mới"
  [[ "$(device_secret)" == "$device_password" ]] || fail "kho mật khẩu trên máy mới"
  [[ "$(recorded)" == noi-dung-phien-thu ]] || fail "bản ghi phiên trên máy mới"
  [[ "$(config)" == cau-hinh-thu ]] || fail "bản cấu hình trên máy mới"
  page "$LOGIN" | grep "<h1>Đăng nhập</h1>" > /dev/null || fail "trang đăng nhập trên máy mới"
  ok "khôi phục trên máy mới chỉ với kho backup, khoá mở kho"
}
cp -Rp "$WORK/kho" "$WORK/kho-moi"
shell "from inventory.models import Site; Site.objects.create(name='Sau backup')"
shell "
from connect.models import DeviceAccount
from vault.client import vault
vault().put(DeviceAccount.objects.get().path('password'), 'sau-backup')"
restore --thu | grep "ĐẠT:" > /dev/null || fail "thử khôi phục"
[[ "$(names)" == "Sau backup Trụ sở" ]] || fail "thử khôi phục làm đổi dữ liệu đang dùng"
[[ "$(device_secret)" == sau-backup ]] || fail "thử khôi phục làm đổi kho mật khẩu đang dùng"
[[ -z "$(docker volume ls -q --filter name=thu-khoi-phuc)" ]] || fail "thử khôi phục chưa dọn chỗ tạm"
ok "thử khôi phục không đụng dữ liệu đang dùng"

# Docker mặc định chỉ đủ khoảng 30 mạng, mỗi hệ thống dùng 14. Lần thử ở trên dọn xong mới dựng máy mới,
# nếu không có lúc ba hệ thống cùng chạy, Docker báo hết dải IP.
(trap - EXIT; new_machine) & new_pid=$!

dc exec -T web sh -c 'rm -r /srv/media/anh'
dc exec -T cong sh -c 'rm -r /srv/cong/phien /srv/cong/cau-hinh'
if restore --dong-y ffffffff > /dev/null 2>&1; then fail "nhận mã bản backup không có"; fi
restore --dong-y > "$WORK/khoi-phuc.log" 2>&1 || { cat "$WORK/khoi-phuc.log"; fail "khôi phục"; }
[[ "$(names)" == "Trụ sở" && "$(photo_sum)" == "$before" ]] || fail "dữ liệu sau khi khôi phục"
[[ "$(device_secret)" == "$device_password" ]] || fail "kho mật khẩu sau khi khôi phục"
[[ "$(recorded)" == noi-dung-phien-thu ]] || fail "bản ghi phiên sau khi khôi phục"
[[ "$(config)" == cau-hinh-thu ]] || fail "bản cấu hình sau khi khôi phục"
[[ "$(dc exec -T backup eve-backup danh-sach)" == *"trước khi khôi phục"* ]] || fail "giữ lại dữ liệu trước khi khôi phục"
if sql eve_app "$DB_APP_PASSWORD" "UPDATE audit_auditevent SET summary = ''" 2> /dev/null; then fail "quyền sau khi khôi phục"; fi
if sql eve_app "$DB_APP_PASSWORD" "CREATE TABLE thu(x int)" 2> /dev/null; then fail "quyền sau khi khôi phục"; fi
ok "khôi phục đủ dữ liệu, ảnh, giữ đúng quyền"
wait "$new_pid" || exit 1
# khoi-phuc.sh dựng lại bằng compose.yaml gốc, trả Prometheus về chu kỳ 10 giây, gui-tin về máy giả lập.
dc up -d --wait --quiet-pull > /dev/null 2>&1 || fail "dựng lại với cấu hình chạy thử"

# Số liệu nằm trong Prometheus, không thuộc bản backup, vì vậy khôi phục xong vẫn còn.
ask() { dc exec -T canh-bao python manage.py shell -v 0 -c "from monitor.prometheus import query; print(*(f'{s.value:g}' for s in query('$1')))"; }
collected() { echo "$(ask 'count(probe_success{job!="internet"} == 0)') $(ask 'count(probe_success{job!="internet"} == 1)') $(ask 'count(up{job="he-thong"} == 1)')"; }
for _ in $(seq 15); do [[ "$(collected)" == "1 17 3" ]] && break; sleep 3; done
[[ "$(collected)" == "1 17 3" ]] || fail "Prometheus kiểm tra kết nối thiết bị, ba bộ thu số liệu: $(collected)"
lost() { dc exec -T canh-bao python manage.py shell -v 0 -c "from alerts.models import Incident, Message; print(Incident.objects.open().filter(kind='lost').count(), Message.objects.exclude(released_at=None).filter(incidents__kind='lost').count())"; }
for _ in $(seq 24); do [[ "$(lost)" == "1 1" ]] && break; sleep 5; done
[[ "$(lost)" == "1 1" ]] || fail "một thiết bị mất kết nối thì có một sự cố, một tin: $(lost)"
ok "phát hiện sự cố, xếp tin chờ gửi"
shell "
from delivery.models import DeliverySettings
row = DeliverySettings(pk=1, chat_kind='zalo', zalo_chat='chat-1', mail_user='eve@example.com', mail_to='a@example.com')
for name in DeliverySettings.SECRETS: row.set_secret(name, 'khoa-thu-kenh-gui')
row.save()
from alerts.models import Incident
incident = Incident.objects.open().get(kind='lost')
incident.remind_at = incident.started_at
incident.save()
"
outside() { dc logs --no-log-prefix internet-gia 2> /dev/null; }
sent() { [[ "$(outside | grep '"chat"' | grep -c SW-TAT)" == 1 && "$(outside | grep '"mail"' | grep -c SW-TAT)" == 1 && "$(outside | grep -c '"ping"')" -ge 1 ]]; }
for _ in $(seq 15); do sent && break; sleep 3; done
sent || fail "gửi tin qua chat, email, báo Healthchecks.io: $(outside | tail -5)"
if dc logs gui-tin 2> /dev/null | grep "khoa-thu" > /dev/null; then fail "khoá nằm trong nhật ký của gui-tin"; fi
ok "tin nhắc tới chat, email, tín hiệu tới Healthchecks.io"
kept="$(ask 'sum(count_over_time(probe_success[1h]))')"
ok "thu số liệu: phân biệt được thiết bị còn kết nối, thiết bị mất kết nối"
compared="$(dc exec -T canh-bao python manage.py shell -v 0 -c "$(cat scripts/gia-lap/doi-chieu.py)")"
[[ "$compared" == KHOP ]] || fail "số liệu thiết bị giả lập:
$compared"
ok "đọc đúng số liệu 15 dòng thiết bị giả lập (SNMP, agent Windows, Linux có chứng chỉ)"

# Thiết bị thử không có SNMP. Câu trả lời đúng là hết giờ chờ, không phải thiếu bộ mật khẩu.
try_snmp() { shell "
from inventory.models import Device
from monitor import trial
from monitor.models import SnmpAccount
print(*(line.title for line in trial.run(Device.objects.get(name='FW-THU'), 'other', SnmpAccount.objects.get(name='SNMP-THU')).lines), sep=', ')"; }
[[ "$(try_snmp)" == "Kết nối, SNMP không trả lời" ]] || fail "snmp_exporter nhận mật khẩu SNMP: $(try_snmp)"
[[ "$(ask 'count(up{job="snmp"})')" == 15 ]] || fail "Prometheus hỏi thiết bị SNMP"
[[ "$(dc exec -T canh-bao stat -c %a /srv/mat-khau-snmp/bo-mat-khau.yml)" == 600 ]] || fail "quyền của file mật khẩu SNMP"
snmp_config="$(shell "from urllib.request import urlopen; print(urlopen('http://snmp_exporter:9116/config').read().decode())")"
[[ "$snmp_config" == *"username: eve"* ]] || fail "đọc cấu hình snmp_exporter"
if grep -qF "$snmp_password" <<< "$snmp_config$(dc logs 2>&1)$(sql eve_app "$DB_APP_PASSWORD" "SELECT * FROM monitor_snmpaccount")"; then fail "lộ mật khẩu SNMP"; fi
for value in "$device_password" "$BAO_SEAL_KEY" "$BAO_WEB_SECRET" "$BAO_CONG_SECRET"; do
  if grep -qF "$value" <<< "$(dc logs 2>&1)"; then fail "lộ mật khẩu, khoá của kho trong nhật ký"; fi
done
ok "mật khẩu SNMP tới được snmp_exporter, không nằm trong nhật ký, cơ sở dữ liệu"

# NAS gọi vào từ ngoài Docker nên đi qua caddy. Lần đầu sai IP phải bị từ chối, địa chỉ có mã không nằm trong nhật ký.
nas_token="$(shell "
from backups.models import BackupSource
from inventory.models import Device
source = BackupSource(device=Device.objects.get(name='GIA-synology')); print(source.new_token()); source.save()")"
nas_send() { page -o /dev/null -w '%{http_code}' -d '{"text": "Backup task \"SRV-THU\" on NAS has failed."}' "https://eve.internal/nhan/backup/$1"; }
[[ "$(nas_send "$nas_token") $(nas_send sai-ma)" == "404 404" ]] || fail "nhận kết quả backup từ IP lạ"
shell "from backups.models import BackupSource; row = BackupSource.objects.get(); row.address = row.refused_ip; row.save()"
[[ "$(nas_send "$nas_token")" == 204 ]] || fail "nhận kết quả backup từ NAS"
backup_alert() { shell "from alerts.models import Incident; print(Incident.objects.open().filter(kind='backup', title='Backup SRV-THU lỗi').count())"; }
for _ in $(seq 15); do [[ "$(backup_alert)" == 1 ]] && break; sleep 2; done
[[ "$(backup_alert)" == 1 ]] || fail "job backup lỗi thì có sự cố"
if dc logs 2>&1 | grep -F -- "$nas_token" > /dev/null; then fail "địa chỉ nhận tin của NAS nằm trong nhật ký"; fi
ok "nhận kết quả backup từ NAS, từ chối IP lạ, không lộ mã trong nhật ký"
[[ "$(shell "from monitor.tls import expiry_of; from datetime import date; print(expiry_of('$PROJECT-gia-windows-agent:9182') > date.today())")" == True ]] || fail "đọc ngày hết hạn SSL"
[[ "$(shell "from inventory.models import Device; print(Device.objects.search('tuong lua thu').get())")" == FW-THU ]] || fail "tìm không dấu"
ok "đọc ngày hết hạn chứng chỉ, tìm không dấu"

# Trợ lý AI đi hết đường thật, chỉ có hãng AI là máy giả lập.
dc exec -T internet-gia touch /tmp/da-nhap-ma
shell "from assistant.client import call; call('connect', way='chatgpt', slot='main', how='code')"
ai_state() { shell "
from assistant.cards import adopt
from assistant.client import call
from assistant.models import AiCard
adopt(call('state')); print('on' if AiCard.objects.filter(way='chatgpt').exists() else call('state')['signing'])"; }
for _ in $(seq 15); do [[ "$(ai_state)" == on ]] && break; sleep 1; done
[[ "$(ai_state)" == on ]] || fail "đăng nhập ChatGPT bằng mã ngắn: $(ai_state)"
shell "
from django.utils import timezone
from assistant import gather
ask = gather.pasted('explain', 'FW-THU 10.20.30.40 loi, password=Hoa-Sen-88')
ask.state, ask.sent_at = 'waiting', timezone.now(); ask.save()"
ai_answer() { shell "from assistant.models import Ask; row = Ask.objects.latest('pk'); print(row.state, row.shown_answer or row.error)"; }
for _ in $(seq 20); do [[ "$(ai_answer)" == done* ]] && break; sleep 1; done
[[ "$(ai_answer)" == "done Đây là câu trả lời giả"* ]] || fail "hỏi AI: $(ai_answer)"
asked="$(outside | grep '"ai"')"
[[ "$asked" == *"[THIETBI-1] [MANG-1].40"* ]] || fail "nội dung tới AI"
if grep -E "FW-THU|10\.20\.30|Hoa-Sen" <<< "$asked" > /dev/null; then fail "nội dung tới AI chưa che"; fi
ai_ip="$(docker inspect "$(dc ps -q internet-gia)" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' | cut -d' ' -f1)"
for way in claude deepseek ollama; do
  shell "
from django.utils import timezone
from assistant import cards, gather
from assistant.models import AiSettings
way = '$way'
if way == 'ollama': assert cards.connect_address(way, 'http://$ai_ip:8080').used_model == 'qwen3:8b'
else: cards.add_key(way, {'claude': 'sk-ant-', 'deepseek': 'sk-'}[way] + 'thu' * 10, agreed=True)
setup = AiSettings.load(); setup.bg_auto, setup.bg_way = False, way; setup.save()
ask = gather.pasted('explain', 'FW-THU 10.20.30.40 loi')
ask.state, ask.sent_at = 'waiting', timezone.now(); ask.save()"
  for _ in $(seq 20); do [[ "$(ai_answer)" == @(done|failed)* ]] && break; sleep 1; done
  [[ "$(ai_answer)" == "done Đây là câu trả lời giả"* ]] || fail "hỏi $way: $(ai_answer)"
done
asked="$(outside | grep '"ai"')"
# Không đếm câu thử lúc lưu key, câu nhờ AI chọn model.
for path in /responses /v1/messages /chat/completions /api/chat; do
  [[ "$(grep -F 'THIETBI-1' <<< "$asked" | grep -cF "$path\"")" == 1 ]] || fail "số câu tới AI: $path"
done
if grep -E "FW-THU|10\.20\.30|Hoa-Sen" <<< "$asked" > /dev/null; then fail "nội dung tới Claude, DeepSeek, Ollama chưa che"; fi
# Trò chuyện: AI xin một việc nhỏ, một việc quá quyền. EveSystem làm việc nhỏ, từ chối việc kia.
dc exec -T internet-gia sh -c 'cat > /tmp/cong-cu' <<< '[[["tao_viec", {"noi_dung": "Goi nha mang", "loai": "sua_chua", "han": "2030-01-02", "thiet_bi": "[THIETBI-1]"}], ["chay_lenh", {"lenh": "reboot"}]]]'
shell "
from django.contrib.auth import get_user_model
from chat import actions
actions.ask(get_user_model().objects.first(), 'FW-THU 10.20.30.40 mat mang, tao viec giup anh')"
chat_turn() { shell "from chat.models import Turn; turn = Turn.objects.latest('pk'); print(turn.state, *[step.state for step in turn.steps.all()], turn.answer or turn.error)"; }
for _ in $(seq 20); do [[ "$(chat_turn)" == @(done|failed|held)* ]] && break; sleep 1; done
[[ "$(chat_turn)" == "done done refused Đây là câu trả lời giả"* ]] || fail "trò chuyện: $(chat_turn)"
[[ "$(shell "from work.models import Task; print(Task.objects.latest('pk'), Task.objects.latest('pk').device)")" == "Goi nha mang FW-THU" ]] || fail "việc do trợ lý tạo"
if outside | grep '"ai"' | grep -E "FW-THU|10\.20\.30" > /dev/null; then fail "trò chuyện gửi tên chưa che"; fi
# Chữ trong cơ sở dữ liệu phải là bản đã mã hoá, chỉ ba container có khoá.
chat_dump="$(dc exec -T -e PGPASSWORD="$DB_OWNER_PASSWORD" postgres pg_dump -h 127.0.0.1 -U eve_owner -d evesystem --data-only -t 'chat_*')"
grep -F "COPY public.chat_turn" <<< "$chat_dump" > /dev/null || fail "không đọc được bảng trò chuyện"
if grep -E "mat mang|Đây là câu trả lời giả" <<< "$chat_dump" > /dev/null; then fail "trò chuyện nằm dạng chữ thường trong cơ sở dữ liệu"; fi
key_holders="$(for id in $(dc ps -aq); do docker inspect "$id" --format '{{index .Config.Labels "com.docker.compose.service"}} {{range .Config.Env}}{{println .}}{{end}}' | awk 'NR == 1 {name = $1; sub(/^[^ ]* /, "")} /^CHAT_SECRET=./ {print name}'; done | sort | tr '\n' ' ')"
[[ "$key_holders" == "khoi-tao tro-ly web " ]] || fail "container có khoá trò chuyện: $key_holders"
ok "trò chuyện được mã hoá trong cơ sở dữ liệu, chỉ web, tro-ly có khoá"
ai_disk="$(dc exec -T -u 10001 cong-ai sh -c 'cat /ket-noi/*')"
[[ -n "$ai_disk" ]] || fail "mã đăng nhập chưa được cất"
if grep -aE "MA-LAM-MOI-THU|Hoa-Sen|thuthuthu" <<< "$ai_disk$(dc logs web tro-ly cong-ai 2>&1)" > /dev/null; then fail "lộ mã đăng nhập ChatGPT, API key"; fi
[[ -z "$(dc exec -T cong-ai env | grep -E 'SECRET|PASSWORD' || true)" ]] || fail "cong-ai có mật khẩu trong biến môi trường"
postgres_ip="$(docker inspect "$(dc ps -q postgres)" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')"
reach() { dc exec -T -u 10001 "$1" python -c "import socket; socket.create_connection(('$2', $3), 3)" 2> /dev/null; }
if reach cong-ai "$postgres_ip" 5432; then fail "cong-ai tới được cơ sở dữ liệu"; fi
if reach tro-ly "$prometheus_ip" 9090; then fail "tro-ly ra được mạng LAN"; fi
if reach gui-tin cong-ai 8090; then fail "gui-tin tới được cong-ai"; fi
# Chỉ xem chương trình chính. Lệnh hỏi còn sống không của Docker cũng là python nhưng chạy bằng quyền lúc đầu.
program_rights() { dc exec -T "$1" sh -c 'grep -h "^CapEff" $(grep -lE "^PPid:.1$" /proc/[0-9]*/status)' | tr -d '\t'; }
# Máy giả lập đóng vai một máy trong mạng nội bộ, mở thêm cổng 9999. Hai container chỉ tới được cổng đã khai báo.
dc exec -T -d internet-gia python -m http.server 9999 --directory /gia-lap
for _ in {1..10}; do reach internet-gia internet-gia 9999 && break; sleep 1; done
reach internet-gia internet-gia 9999 || fail "chưa mở được cổng thử hàng rào mạng"
# Bật chương trình thật của Anthropic, lấy tới link đăng nhập.
[[ "$(shell "from assistant.client import call; print(call('connect', timeout=60, way='claude_code', slot='main')['signing']['link']); call('cancel')")" == https://claude.ai/oauth/authorize* ]] || fail "link đăng nhập Claude Code"
if reach web "$(docker inspect "$(dc ps -q claude-code)" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_hoi-claude\").IPAddress}}")" 8093; then fail "web tới được claude-code"; fi
if reach claude-code duong-claude 8090; then fail "claude-code tới được cong-ai"; fi
[[ "$(program_rights claude-code)" == CapEff:0000000000000000 ]] || fail "claude-code còn quyền đổi luật mạng"
[[ -z "$(dc exec -T claude-code env | grep -E 'SECRET|PASSWORD|TOKEN' || true)" ]] || fail "claude-code có mật khẩu trong biến môi trường"
ok "Claude Code: chạy trong container riêng, chỉ cong-ai gọi vào được, không tới được mạng nội bộ"
for name in cong-ai gui-tin; do
  reach "$name" internet-gia 8080 || fail "hàng rào chặn nhầm $name"
  if reach "$name" internet-gia 9999; then fail "$name tới được mạng nội bộ"; fi
  [[ "$(program_rights "$name")" == CapEff:0000000000000000 ]] || fail "$name còn quyền đổi luật mạng"
done
ok "hàng rào mạng: cong-ai, gui-tin chỉ tới nơi đã khai báo, không tới máy khác trong mạng nội bộ, không còn quyền đổi luật"
ok "trợ lý AI: hỏi được bốn hãng, trò chuyện tạo được việc, bị từ chối khi xin chạy lệnh, chỉ gửi bản đã che, mã đăng nhập được mã hoá, cổng AI không tới được cơ sở dữ liệu"

docker run --rm --network none --entrypoint promtool -v "$PWD/docker/prometheus/thu:/thu:ro" "$(docker inspect "$(dc ps -q prometheus)" --format '{{.Image}}')" test rules /thu/luu-luong.yml /thu/ups-dhcp.yml /thu/cong.yml > /dev/null || fail "tính mức thường của lưu lượng, cổng gần đầy, số liệu UPS, DHCP"
ok "lưu lượng lạ: gấp 3 lần thì báo, gấp 2 lần, tăng ngắn, việc hằng tuần, cổng đang học thì không"

# Container đo tốc độ: chỉ canh-bao gọi vào được, không có gì để lộ. Không đo thật khi chạy thử.
speed_ip="$(docker inspect "$(dc ps -q do-toc-do)" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_hoi-toc-do\").IPAddress}}")"
[[ "$(dc exec -T canh-bao python manage.py shell -v 0 -c "from internet import client; print(client.state()['busy'] in (True, False))" 2> /dev/null)" == True ]] || fail "canh-bao không gọi được do-toc-do"
if reach web "$speed_ip" 8094; then fail "web tới được do-toc-do"; fi
if reach do-toc-do "$postgres_ip" 5432; then fail "do-toc-do tới được cơ sở dữ liệu"; fi
if reach do-toc-do "$prometheus_ip" 9090; then fail "do-toc-do ra được mạng LAN"; fi
[[ "$(program_rights do-toc-do)" == CapEff:0000000000000000 ]] || fail "do-toc-do còn quyền đổi luật mạng"
[[ -z "$(dc exec -T do-toc-do env | grep -E 'SECRET|PASSWORD|TOKEN' || true)" ]] || fail "do-toc-do có mật khẩu trong biến môi trường"
dc exec -T -u 10001 do-toc-do librespeed-cli --version > /dev/null || fail "librespeed-cli không chạy"
dc exec -T prometheus cat /muc-tieu/internet.json | grep -F 1.1.1.1 > /dev/null || fail "chưa ghi nơi ping ra Internet"
ok "đo Internet: có nơi ping, container đo chạy riêng, không tới được cơ sở dữ liệu, mạng nội bộ"

# Trình duyệt riêng: chỉ tới nơi cong cho phép, tự nó không gọi ra được đâu, đóng xong thì container chạy lại sạch.
browser_run() { docker inspect "$(dc ps -q trinh-duyet)" --format '{{.State.StartedAt}}'; }
[[ "$(program_rights trinh-duyet)" == CapEff:0000000000000000 ]] || fail "trinh-duyet còn quyền đổi luật mạng"
cong_ip="$(docker inspect "$(dc ps -q cong)" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_trinh-duyet\").IPAddress}}")"
[[ -n "$cong_ip" ]] || fail "không đọc được địa chỉ của cong"
if reach trinh-duyet "$cong_ip" 8000; then fail "trinh-duyet tự gọi được cong"; fi
if reach web "$(docker inspect "$(dc ps -q trinh-duyet)" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')" 8092; then fail "web tới được trinh-duyet"; fi
started="$(browser_run)"
browsed="$(dc exec -T -e NOI_DEN="$prometheus_ip:9090" cong python manage.py shell -v 0 -c "$(cat scripts/gia-lap/trinh-duyet.py)" 2> /dev/null)"
[[ "$browsed" == DUNG ]] || fail "trình duyệt riêng: $browsed"
for _ in $(seq 10); do [[ "$(browser_run)" != "$started" ]] && break; sleep 1; done
[[ "$(browser_run)" != "$started" ]] || fail "trinh-duyet không chạy lại sau khi đóng phiên"
ok "trình duyệt riêng: tới đúng thiết bị đã mở, không tới nơi khác, xong thì xoá sạch"

# Lần quét xếp hàng từ đầu, giờ xem kết quả.
scan_state() { shell "
from scans.models import Scan
from security.models import Finding
print(*[scan.state for scan in Scan.objects.order_by('pk')], *sorted(Finding.objects.filter(source='scan', place='$weak_ip').values_list('key', flat=True)))"; }
for _ in $(seq 60); do [[ "$(scan_state)" == *"running"* || "$(scan_state)" == *"waiting"* ]] || break; sleep 3; done
[[ "$(scan_state)" == "stopped done scan:$weak_ip:ftp-anon scan:$weak_ip:nvt:1.3.6.1.4.1.25623.1.0.1 scan:$weak_ip:redis scan:$weak_ip:telnet" ]] || fail "kết quả quét: $(scan_state)"
deep_hosts="$(docker logs "$PROJECT-gia-greenbone" 2> /dev/null | tr ' ' '\n')"
grep -xF "$weak_ip" <<< "$deep_hosts" > /dev/null || fail "Greenbone không nhận máy cần quét sâu"
if grep -xF "$spared_ip" <<< "$deep_hosts" > /dev/null; then fail "Greenbone nhận cả IP loại trừ"; fi
if dc logs web canh-bao bo-quet 2>&1 | grep -F mat-khau-gmp > /dev/null; then fail "lộ mật khẩu Greenbone trong nhật ký"; fi
# Gọi thẳng bo-quet với IP công khai, bỏ qua mọi kiểm tra của web, rồi giả như nó bị chiếm.
ask_scanner() { dc exec -T canh-bao python -c "
import json, urllib.request as u
u.urlopen(u.Request('http://bo-quet:8091/start', json.dumps({'job': 'thu', 'kind': 'find', 'targets': ['$1']}).encode()), timeout=5)" 2> /dev/null; }
if ask_scanner 8.8.8.8; then fail "bo-quet nhận IP công khai"; fi
if reach bo-quet 8.8.8.8 53; then fail "bo-quet ra được Internet"; fi
if reach bo-quet "$postgres_ip" 5432; then fail "bo-quet tới được cơ sở dữ liệu"; fi
if reach web "$(on_scan_net "$(dc ps -q bo-quet)")" 8091; then fail "web tới được bo-quet"; fi
[[ "$(program_rights bo-quet)" == CapEff:0000000000000000 ]] || fail "bộ quét chưa bỏ hết quyền"
touched="$(docker logs "$PROJECT-gia-nghe" 2> /dev/null)"
grep -x "ip $weak_ip" <<< "$touched" > /dev/null || fail "người nghe không thấy gói tin nào"
if grep -E " (8\.8\.8\.8|${spared_ip//./\\.}|10\.99\.99\.[0-9]+)$" <<< "$touched" > /dev/null; then fail "có gói tin tới IP công khai, IP loại trừ hoặc dải chưa có văn bản"; fi
beyond="$(grep "^arp ${weak_ip%.*}\." <<< "$touched" | awk -F. '$4 >= 16' || true)"
[[ -z "$beyond" ]] || fail "có gói tin ra ngoài dải: $beyond"
ok "quét lỗ hổng: tìm đúng ba lỗi của máy yếu, không gói tin nào tới IP công khai, IP loại trừ, ngoài dải, dải chưa có văn bản"

if dc exec -T canh-bao python -c "import socket; socket.create_connection(('$prometheus_ip', 9090), 3)" 2> /dev/null; then fail "canh-bao ra được mạng LAN"; fi
ok "bộ xét cảnh báo không ra được mạng LAN, Internet"

dc restart --timeout 20 > /dev/null 2>&1
for _ in $(seq 40); do page "$LOGIN" | grep "<h1>Đăng nhập</h1>" > /dev/null && break; sleep 1; done
page "$LOGIN" | grep "<h1>Đăng nhập</h1>" > /dev/null || fail "khởi động lại"
for _ in $(seq 20); do [[ "$(device_secret 2> /dev/null)" == "$device_password" ]] && break; sleep 1; done
[[ "$(device_secret)" == "$device_password" ]] || fail "kho mật khẩu tự mở sau khi khởi động lại"
ok "chạy lại bình thường sau khi khởi động lại, kho mật khẩu tự mở"
for _ in $(seq 10); do now="$(ask 'sum(count_over_time(probe_success[1h]))' 2> /dev/null || true)"; (( ${now:-0} >= kept )) && break; sleep 3; done
(( ${now:-0} >= kept )) || fail "mất số liệu sau khi khởi động lại"
ok "số liệu cũ còn đủ sau khi khởi động lại"
