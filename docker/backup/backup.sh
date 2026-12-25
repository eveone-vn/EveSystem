#!/bin/bash
# Backup EveSystem bằng restic: cơ sở dữ liệu, ảnh, bản ghi phiên, kho mật khẩu. Dữ liệu được mã hoá trước khi ghi ra đích.
#   eve-backup khoi-tao        tạo kho backup, chạy một lần
#   eve-backup chay            backup ngay
#   eve-backup truoc-cap-nhat  giữ một bản riêng để quay về, lượt backup sau trong ngày không xoá
#   eve-backup danh-sach       xem các bản đang có
#   eve-backup lich            chạy lúc 02:00 hằng ngày, lỡ giờ thì chạy bù (mặc định)
# Các lệnh còn lại do scripts/khoi-phuc.sh gọi, không gõ tay.
set -euo pipefail

STATE=/trang-thai
REQUEST=/yeu-cau/backup
HOUR="${BACKUP_HOUR:-02:00}"
DUMP=/evesystem.dump
VAULT=http://openbao:8200/v1
# Mã của khoá nằm trong tên file, lúc khôi phục biết ngay khoá đang có mở được bản chụp này hay không.
VAULT_COPY="/kho-mat-khau-$BAO_KEY_ID.snap"
# Lệnh khác đang giữ kho, ví dụ thử khôi phục, thì chờ tối đa 2 phút rồi mới báo lỗi.
restic() { command restic --no-cache --quiet --retry-lock 2m "$@"; }

now() { date +%s; }
note() { echo "$(date '+%F %T') $*"; }
read_state() { cat "$STATE/$1" 2> /dev/null || echo 0; }
write_state() { echo "$2" > "$STATE/$1.tmp" && mv "$STATE/$1.tmp" "$STATE/$1"; }

# Trang Hôm nay, trang Cài đặt đọc file này. $1: đang chạy hay không, $2: mã lỗi, rỗng là không lỗi.
publish() {
  local size
  size="$(du -sb /kho 2> /dev/null | cut -f1 || true)"
  printf '{"last_success": %s, "last_run": %s, "running": %s, "error": "%s", "size": %s}\n' \
    "$(read_state ok)" "$(read_state bat-dau)" "$1" "$2" "${size:-0}" > "$STATE/backup.json.tmp"
  mv "$STATE/backup.json.tmp" "$STATE/backup.json"
}

# Bản chụp do OpenBao mã hoá sẵn bằng khoá mở kho, khoá không nằm trong backup.
# Mật khẩu, token đi qua ống dẫn nên không hiện trong danh sách tiến trình.
vault_copy() {
  local token
  token="$(printf '{"role_id":"backup","secret_id":"%s"}' "$BAO_BACKUP_SECRET" \
    | curl -sf --max-time 20 --data @- "$VAULT/auth/approle/login" | grep -oE '"client_token":"[^"]+"' | cut -d'"' -f4)"
  printf 'X-Vault-Token: %s\n' "$token" | curl -sf --max-time 120 -H @- "$VAULT/sys/storage/raft/snapshot"
}

# Schema nen, nen_chay chỉ chứa view che cột, khoi-tao dựng lại sau mỗi lần khôi phục nên không cần chép.
store() { # $1: nhãn của cơ sở dữ liệu, $2: nhãn của ảnh, kho mật khẩu
  restic backup --host evesystem --tag "$1" --stdin-from-command --stdin-filename evesystem.dump \
    -- pg_dump --format=custom --no-password --exclude-schema='nen*' \
    && restic backup --host evesystem --tag "$2" /anh \
    && restic backup --host evesystem --tag "$2" /tep \
    && restic backup --host evesystem --tag "$2" --stdin-from-command --stdin-filename "${VAULT_COPY#/}" \
      -- "$0" chup-kho
}

# Mỗi ngày chỉ giữ bản mới nhất. Bản giữ trước khi khôi phục, trước khi cập nhật tính riêng,
# nếu không thì lượt backup kế tiếp trong ngày sẽ xoá mất đường quay về.
clean_up() {
  restic forget --host evesystem --tag du-lieu --tag anh --group-by host,tags,paths \
    --keep-daily 7 --keep-weekly 4 --keep-monthly 6 \
    && restic forget --host evesystem --tag truoc-khoi-phuc --tag truoc-cap-nhat --group-by host,tags,paths \
      --keep-last 10 --keep-within 90d --prune
}

keep_before_update() {
  store truoc-cap-nhat truoc-cap-nhat || { note "LỖI: chưa giữ được dữ liệu, đừng cập nhật vội"; return 1; }
  note "Đã giữ dữ liệu trước khi cập nhật. Mã để quay về: $(snapshots --path "$DUMP" --tag truoc-cap-nhat | tail -n 1 | cut -f2)"
}

run() {
  # Chỉ một lượt backup tại một thời điểm, kể cả khi vừa tới giờ vừa có người bấm.
  exec 9> "$STATE/khoa"
  flock -n 9 || { note "Đang có một lượt backup khác chạy"; return 1; }
  write_state bat-dau "$(now)"
  publish true ""
  if ! restic cat config > /dev/null; then
    note "LỖI: không mở được kho backup. Kiểm tra thư mục đích, mật khẩu, lệnh khoi-tao."
    publish false "khong-mo-duoc-kho"
    exec 9>&-
    return 1
  fi
  # Máy bị tắt giữa chừng để lại khoá cũ. Lệnh này chỉ gỡ khoá không còn ai dùng.
  restic unlock || true
  if store du-lieu anh && clean_up; then
    write_state ok "$(now)"
    publish false ""
    note "Backup xong"
    exec 9>&-
  else
    note "LỖI: backup không thành công"
    publish false "backup-loi"
    exec 9>&-
    return 1
  fi
}

# Có người bấm Backup ngay sau lượt chạy gần nhất.
requested() { (( $(stat -c %Y "$REQUEST" 2> /dev/null || echo 0) > $(read_state bat-dau) )); }

schedule() {
  trap 'exit 0' TERM INT
  local slot next=0
  note "Lịch backup hằng ngày lúc $HOUR"
  publish false ""
  while true; do
    if requested; then
      note "Backup theo yêu cầu trên trang Cài đặt"
      run || true
    elif (( $(now) >= next )); then
      next=$(( $(now) + 300 ))
      slot="$(date -d "today $HOUR" +%s)"
      (( $(now) < slot )) && slot="$(date -d "yesterday $HOUR" +%s)"
      if (( $(read_state ok) < slot )); then
        run || next=$(( $(now) + 1800 ))
      fi
    fi
    sleep 5 & wait $!
  done
}

# Mỗi dòng: thời gian, mã. Xếp từ cũ tới mới.
snapshots() {
  restic snapshots --host evesystem --json "$@" | grep -oE '"(time|short_id)":"[^"]+"' | cut -d'"' -f4 | paste - -
}

list() {
  local time id
  local -A label=()
  while read -r time id; do label[$id]="  trước khi khôi phục"; done < <(snapshots --path "$DUMP" --tag truoc-khoi-phuc)
  while read -r time id; do label[$id]="  trước khi cập nhật"; done < <(snapshots --path "$DUMP" --tag truoc-cap-nhat)
  snapshots --path "$DUMP" | while read -r time id; do
    echo "$id  $(date -d "$time" '+%d/%m/%Y %H:%M')${label[$id]:-}"
  done
}

find_data() { # $1: mã bản backup, rỗng là bản hằng ngày mới nhất
  local filter=(--path "$DUMP") found
  [[ -z "$1" ]] && filter+=(--tag du-lieu)
  found="$(snapshots "${filter[@]}")"
  if [[ -n "$1" ]]; then found="$(grep -P "\t\Q$1\E$" <<< "$found")"; else found="$(tail -n 1 <<< "$found")"; fi
  [[ -n "$found" ]] && echo "$found"
}

# Ảnh, bản ghi phiên được lưu ngay sau cơ sở dữ liệu, nên lấy bản đầu tiên từ lúc đó trở đi.
find_files() { # $1: thời gian của bản cơ sở dữ liệu, $2: thư mục
  local from time id last=""
  from="$(date -d "$1" +%s)"
  while read -r time id; do
    last="$id"
    (( $(date -d "$time" +%s) >= from )) && break
  done < <(snapshots --path "$2")
  echo "${last:--}"
}

# Bản chụp kho lưu ngay sau ảnh. In ra mã, hoặc "khac-khoa" khi bản đó dùng khoá khác, "-" khi chưa có.
find_vault() { # $1: thời gian của bản cơ sở dữ liệu
  local from time id
  from="$(date -d "$1" +%s)"
  while read -r time id; do
    (( $(date -d "$time" +%s) >= from )) && { echo "$id"; return; }
  done < <(snapshots --path "$VAULT_COPY")
  if restic snapshots --host evesystem --json | grep -q '"/kho-mat-khau-'; then echo khac-khoa; else echo -; fi
}

# In ra: mã cơ sở dữ liệu, mã ảnh, mã bản ghi phiên, mã bản chụp kho, thời gian. Chưa có thì là "-".
choose() {
  local time id
  read -r time id < <(find_data "$1") || { echo "Không tìm thấy bản backup" >&2; return 1; }
  echo "$id $(find_files "$time" /anh) $(find_files "$time" /tep) $(find_vault "$time") $(date -d "$time" '+%d/%m/%Y %H:%M')"
}

# Nạp trong một giao dịch. Lỗi ở bất kỳ đâu thì chưa COMMIT nên dữ liệu cũ còn nguyên.
restore_data() {
  restic dump "$1" "$DUMP" > /tmp/evesystem.dump
  pg_restore --list /tmp/evesystem.dump > /dev/null
  { echo 'SET client_min_messages = warning; BEGIN; DROP SCHEMA IF EXISTS nen, nen_chay CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
    pg_restore --file - /tmp/evesystem.dump && echo 'COMMIT;'
  } | psql --no-password --quiet --output /dev/null -v ON_ERROR_STOP=1
}

case "${1:-lich}" in
  khoi-tao) command restic --no-cache init ;;
  chay) run ;;
  truoc-cap-nhat) keep_before_update ;;
  danh-sach) list ;;
  lich) schedule ;;
  restic) shift; command restic --no-cache "$@" ;;
  chon) choose "${2:-}" ;;
  truoc-khoi-phuc) store truoc-khoi-phuc truoc-khoi-phuc ;;
  nap-du-lieu) restore_data "$2" ;;
  chup-kho) vault_copy ;;
  xuat-kho) restic dump "$2" "$VAULT_COPY" ;;
  xuat-anh) restic dump "$2" /anh ;;
  xuat-tep) restic dump "$2" /tep ;;
  kiem-tra-kho) restic check ;;
  *) echo "Lệnh không có: $1" >&2; exit 2 ;;
esac
