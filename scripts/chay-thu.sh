#!/usr/bin/env bash
# Dựng cả hệ thống với dữ liệu tạm rồi kiểm tra từ ngoài vào. Xong thì xoá sạch.
# Dùng cổng 80, 443 của 127.0.0.1 nên không chạy trên VM đang có EveSystem thật.
set -euo pipefail
cd "$(dirname "$0")/.."

WORK="$(mktemp -d)"
FILES=(-f compose.yaml -f scripts/gia-lap/internet.yaml)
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

new_env() { # $1: thư mục kho backup, $2: mật khẩu của kho
  {
    echo "EVE_HOST=eve.internal"; echo "EVE_BIND_IP=$IP"; echo "EVE_BACKUP_DIR=$1"
    echo "EVE_UID=$(id -u)"; echo "EVE_GID=$(id -g)"; echo "RESTIC_PASSWORD=$2"
    for name in DJANGO_SECRET_KEY DB_SUPERUSER_PASSWORD DB_OWNER_PASSWORD DB_APP_PASSWORD DB_BACKUP_PASSWORD; do
      echo "$name=$(openssl rand -hex 32)"
    done
  } > "$ENV"
  EVE_ENV_FILE="$ENV" scripts/khoa-kho.sh tao > /dev/null
  # shellcheck disable=SC1090
  source "$ENV"
}
new_env "$WORK/kho" "$(openssl rand -hex 32)"
mkdir "$WORK/kho"

# Bản thật đọc mỗi 60 giây, ổ đĩa 5 phút. Rút ngắn để khỏi chờ, phần còn lại của cấu hình giữ nguyên.
mkdir "$WORK/prometheus"
sed -E 's/(scrape_interval|scrape_timeout): (60s|30s|5m)/\1: 10s/' docker/prometheus/prometheus.yml > "$WORK/prometheus/prometheus.yml"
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
css="$(page "$LOGIN" | grep -o '/static/css/[^"]*')"
[[ "$(page -o /dev/null -w '%{http_code}' "https://eve.internal$css")" == 200 ]] || fail "file giao diện"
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
if sql eve_backup "$DB_BACKUP_PASSWORD" "SELECT 1 FROM pg_authid" 2> /dev/null; then fail "eve_backup đọc được mật khẩu băm của cơ sở dữ liệu"; fi
ok "tài khoản cơ sở dữ liệu đúng quyền, nhật ký kiểm toán không sửa được"

# Thiết bị SNMP, agent Windows, agent Linux giả lập. Khai báo sớm để có số liệu lúc đối chiếu ở cuối.
fake() { # $1: tên, phần còn lại: lệnh
  local name="$1"; shift
  docker run -d --label evesystem-gia-lap --name "$PROJECT-gia-$name" --network "${PROJECT}_ra-lan" \
    -v "$PWD/scripts/gia-lap:/gia-lap:ro" -v "$WORK/agent:/agent" --entrypoint "" "evesystem-app:${EVE_TAG:-dev}" "$@" > /dev/null
  addresses+=" $name=$(docker inspect "$PROJECT-gia-$name" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_ra-lan\").IPAddress}}")"
}
addresses="" fakes=(mikrotik fortigate esxi synology windows cisco cisco-sb ruijie unifi aruba-ap aruba-s aruba-cx idrac)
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
task.close()"

# Kho mật khẩu: mỗi container đúng quyền của mình, trang web không đọc được mật khẩu nào.
for name in canh-bao cong doc-cau-hinh web; do
  [[ "$(dc exec -T "$name" python manage.py shell -v 0 -c "$(cat scripts/gia-lap/quyen-kho.py)")" == DUNG ]] || fail "quyền của $name trong kho mật khẩu"
done
device_secret() { dc exec -T cong python manage.py shell -v 0 -c "from connect.models import DeviceAccount; print(DeviceAccount.objects.get().secret('password'))"; }
[[ "$(device_secret)" == "$device_password" ]] || fail "đọc mật khẩu thiết bị trong kho"
[[ "$(page -o /dev/null -w '%{http_code} %{redirect_url}' https://eve.internal/cong/snmp/00000000-0000-0000-0000-000000000000/xem)" == "302 https://eve.internal/dang-nhap"* ]] || fail "cổng kết nối phải đòi đăng nhập"
# Trang ở máy chủ khác mở WebSocket thì bị từ chối, kể cả khi trình duyệt đã đăng nhập.
[[ "$(page --http1.1 -o /dev/null -w '%{http_code}' -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: '"$(openssl rand -base64 16)" -H 'Origin: https://xau.example' https://eve.internal/cong/phien/00000000-0000-0000-0000-000000000000/noi)" == 403 ]] || fail "WebSocket nhận trang ở máy chủ khác"
in_gateway() { dc exec -T cong python manage.py shell -v 0 -c "from accounts.models import User; from connect import recording; from connect.models import DeviceAccount, Session; $1"; }
in_gateway "
account = DeviceAccount.objects.get()
session = Session.objects.create(device=account.device, account=account, username='eve', user=User.objects.get(), reason='dinh-ky', has_recording=True)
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
kept="$(dc exec -T backup eve-backup truoc-cap-nhat | grep -oE '[0-9a-f]{8}$')" || fail "giữ dữ liệu trước khi cập nhật"
for _ in 1 2; do dc exec -T backup eve-backup chay > /dev/null; done
list="$(dc exec -T backup eve-backup danh-sach)"
[[ "$list" == *"$kept"*"trước khi cập nhật"* ]] || fail "bản giữ trước khi cập nhật bị lượt backup sau xoá"
# restic luôn giữ thêm bản cũ nhất khi chưa đủ số bản.
(( $(grep -vc "trước khi" <<< "$list") <= 2 )) || fail "dọn bớt bản backup trong ngày"
ok "bản giữ trước khi cập nhật còn nguyên sau 2 lượt backup trong ngày"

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
cp -R "$WORK/kho" "$WORK/kho-moi"
(trap - EXIT; new_machine) & new_pid=$!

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
collected() { echo "$(ask 'count(probe_success == 0)') $(ask 'count(probe_success == 1)') $(ask 'count(up{job="he-thong"} == 1)')"; }
for _ in $(seq 15); do [[ "$(collected)" == "1 16 3" ]] && break; sleep 3; done
[[ "$(collected)" == "1 16 3" ]] || fail "Prometheus kiểm tra kết nối thiết bị, ba bộ thu số liệu: $(collected)"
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
ok "đọc đúng số liệu 14 dòng thiết bị giả lập (SNMP, agent Windows, Linux có chứng chỉ)"

# Thiết bị thử không có SNMP. Câu trả lời đúng là hết giờ chờ, không phải thiếu bộ mật khẩu.
try_snmp() { shell "
from inventory.models import Device
from monitor import trial
from monitor.models import SnmpAccount
print(*(line.title for line in trial.run(Device.objects.get(name='FW-THU'), 'other', SnmpAccount.objects.get(name='SNMP-THU')).lines), sep=', ')"; }
[[ "$(try_snmp)" == "Kết nối, SNMP không trả lời" ]] || fail "snmp_exporter nhận mật khẩu SNMP: $(try_snmp)"
[[ "$(ask 'count(up{job="snmp"})')" == 14 ]] || fail "Prometheus hỏi thiết bị SNMP"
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
