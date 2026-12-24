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
  -v "$PWD/app/scanner/tests/fake_greenbone.py:/gia.py:ro" -v "$WORK/gmp.crt:/gmp.crt:ro" -v "$WORK/gmp.key:/gmp.key:ro" \
  --entrypoint "" "evesystem-app:${EVE_TAG:-dev}" python /gia.py /gmp.crt /gmp.key mat-khau-gmp > /dev/null
gmp_ip="$(on_scan_net "$PROJECT-gia-greenbone")" gmp_mark="$(openssl x509 -in "$WORK/gmp.crt" -outform der | sha256sum | cut -d' ' -f1)"
dc exec -T -e YEU="$weak_ip" -e LOAI_TRU="$spared_ip" -e GMP_IP="$gmp_ip" -e GMP_MARK="$gmp_mark" web python manage.py shell -v 0 -c "$(cat scripts/gia-lap/khai-bao-quet.py)"

prometheus_ip="$(docker inspect "$(dc ps -q prometheus)" --format "{{(index .NetworkSettings.Networks \"${PROJECT}_ra-lan\").IPAddress}}")"
snmp_password="$(openssl rand -hex 16)"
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
Monitor.objects.create(device=fw, method='snmp3', account=snmp)
Monitor.objects.create(device=off, method='ping')
task = Task.objects.create(title='Việc có ảnh', kind='check', device=fw, site=site, assignee=User.objects.get())
out = BytesIO(); Image.new('RGB', (900, 600), 'red').save(out, 'JPEG'); out.size = out.tell(); out.seek(0)
photos.store(task, photos.clean_all([out]))
task.close()"
dc exec -T backup eve-backup chay
dc exec -T backup bash -c 'restic --no-cache dump --tag du-lieu latest evesystem.dump | pg_restore --list | grep -q core_jobrun' || fail "đọc lại bản backup"
[[ -z "$(grep -rl core_jobrun "$WORK/kho" || true)" ]] || fail "bản backup chưa mã hoá"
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

# Như trên VM mới: ổ dữ liệu trống, mật khẩu cơ sở dữ liệu mới, chỉ còn bản sao kho backup với mật khẩu của kho.
new_machine() {
  PROJECT=evesystem-thu-moi ENV="$WORK/env-moi" IP=127.0.0.2
  new_env "$WORK/kho-moi" "$RESTIC_PASSWORD"
  restore --dong-y > "$WORK/moi.log" 2>&1 || { cat "$WORK/moi.log"; fail "khôi phục trên máy mới"; }
  [[ "$(names)" == "Trụ sở" && "$(photo_sum)" == "$before" ]] || fail "dữ liệu trên máy mới"
  page "$LOGIN" | grep "<h1>Đăng nhập</h1>" > /dev/null || fail "trang đăng nhập trên máy mới"
  ok "khôi phục trên máy mới chỉ với kho backup"
}
cp -R "$WORK/kho" "$WORK/kho-moi"
(trap - EXIT; new_machine) & new_pid=$!

shell "from inventory.models import Site; Site.objects.create(name='Sau backup')"
restore --thu | grep "ĐẠT:" > /dev/null || fail "thử khôi phục"
[[ "$(names)" == "Sau backup Trụ sở" ]] || fail "thử khôi phục làm đổi dữ liệu đang dùng"
[[ -z "$(docker volume ls -q --filter name=thu-khoi-phuc)" ]] || fail "thử khôi phục chưa dọn chỗ tạm"
ok "thử khôi phục không đụng dữ liệu đang dùng"

dc exec -T web sh -c 'rm -r /srv/media/anh'
if restore --dong-y ffffffff > /dev/null 2>&1; then fail "nhận mã bản backup không có"; fi
restore --dong-y > "$WORK/khoi-phuc.log" 2>&1 || { cat "$WORK/khoi-phuc.log"; fail "khôi phục"; }
[[ "$(names)" == "Trụ sở" && "$(photo_sum)" == "$before" ]] || fail "dữ liệu sau khi khôi phục"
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
shell "from assistant.client import call; call('connect')"
ai_state() { shell "from assistant.client import call; print(call('state')['chatgpt']['state'])"; }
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
from assistant import gather
from assistant.client import call
from assistant.models import AiSettings
way, address = '$way', 'http://$ai_ip:8080'
if way == 'ollama': assert call('models', way=way, address=address)['models'] == ['qwen3:8b']
else: call('save_key', way=way, value={'claude': 'sk-ant-', 'deepseek': 'sk-'}[way] + 'thu' * 10)
setup = AiSettings.load(); setup.way, setup.ollama_url = way, address; setup.save()
ask = gather.pasted('explain', 'FW-THU 10.20.30.40 loi')
ask.state, ask.sent_at = 'waiting', timezone.now(); ask.save()"
  for _ in $(seq 20); do [[ "$(ai_answer)" == @(done|failed)* ]] && break; sleep 1; done
  [[ "$(ai_answer)" == "done Đây là câu trả lời giả"* ]] || fail "hỏi $way: $(ai_answer)"
done
asked="$(outside | grep '"ai"')"
[[ "$(wc -l <<< "$asked")" == 4 ]] || fail "số câu tới AI"
if grep -E "FW-THU|10\.20\.30|Hoa-Sen" <<< "$asked" > /dev/null; then fail "nội dung tới Claude, DeepSeek, Ollama chưa che"; fi
# Trò chuyện: AI xin một việc nhỏ, một việc quá quyền. EveSystem làm việc nhỏ, từ chối việc kia.
dc exec -T internet-gia sh -c 'cat > /tmp/cong-cu' <<< '[[["tao_viec", {"noi_dung": "Goi nha mang", "loai": "sua_chua", "han": "2030-01-02", "thiet_bi": "[THIETBI-1]"}], ["chay_lenh", {"lenh": "reboot"}]]]'
shell "
from django.contrib.auth import get_user_model
from assistant.models import AiSettings
from chat import actions
setup = AiSettings.load(); setup.way = 'chatgpt'; setup.save()
actions.ask(get_user_model().objects.first(), 'FW-THU 10.20.30.40 mat mang, tao viec giup anh')"
chat_turn() { shell "from chat.models import Turn; turn = Turn.objects.latest('pk'); print(turn.state, *[step.state for step in turn.steps.all()], turn.answer or turn.error)"; }
for _ in $(seq 20); do [[ "$(chat_turn)" == @(done|failed|held)* ]] && break; sleep 1; done
[[ "$(chat_turn)" == "done done refused Đây là câu trả lời giả"* ]] || fail "trò chuyện: $(chat_turn)"
[[ "$(shell "from work.models import Task; print(Task.objects.latest('pk'), Task.objects.latest('pk').device)")" == "Goi nha mang FW-THU" ]] || fail "việc do trợ lý tạo"
if outside | grep '"ai"' | grep -E "FW-THU|10\.20\.30" > /dev/null; then fail "trò chuyện gửi tên chưa che"; fi
ai_disk="$(dc exec -T cong-ai sh -c 'cat /ket-noi/*')"
[[ -n "$ai_disk" ]] || fail "mã đăng nhập chưa được cất"
if grep -aE "MA-LAM-MOI-THU|Hoa-Sen|thuthuthu" <<< "$ai_disk$(dc logs web tro-ly cong-ai 2>&1)" > /dev/null; then fail "lộ mã đăng nhập ChatGPT, API key"; fi
[[ -z "$(dc exec -T cong-ai env | grep -E 'SECRET|PASSWORD' || true)" ]] || fail "cong-ai có mật khẩu trong biến môi trường"
postgres_ip="$(docker inspect "$(dc ps -q postgres)" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')"
reach() { dc exec -T "$1" python -c "import socket; socket.create_connection(('$2', $3), 3)" 2> /dev/null; }
if reach cong-ai "$postgres_ip" 5432; then fail "cong-ai tới được cơ sở dữ liệu"; fi
if reach tro-ly "$prometheus_ip" 9090; then fail "tro-ly ra được mạng LAN"; fi
if reach gui-tin cong-ai 8090; then fail "gui-tin tới được cong-ai"; fi
ok "trợ lý AI: hỏi được bốn hãng, trò chuyện tạo được việc, bị từ chối khi xin chạy lệnh, chỉ gửi bản đã che, mã đăng nhập được mã hoá, cổng AI không tới được cơ sở dữ liệu"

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
[[ "$(dc exec -T bo-quet sh -c 'grep -hE "^CapEff" $(grep -lE "^Name:.*python" /proc/[0-9]*/status)' | tr -d '\t')" == CapEff:0000000000000000 ]] || fail "bộ quét chưa bỏ hết quyền"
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
ok "chạy lại bình thường sau khi khởi động lại"
for _ in $(seq 10); do now="$(ask 'sum(count_over_time(probe_success[1h]))' 2> /dev/null || true)"; (( ${now:-0} >= kept )) && break; sleep 3; done
(( ${now:-0} >= kept )) || fail "mất số liệu sau khi khởi động lại"
ok "số liệu cũ còn đủ sau khi khởi động lại"
