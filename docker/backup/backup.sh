#!/bin/bash
# Backup EveSystem bằng restic: cơ sở dữ liệu, ảnh. Dữ liệu được mã hoá trước khi ghi ra đích.
#   eve-backup khoi-tao    tạo kho backup, chạy một lần
#   eve-backup chay        backup ngay
#   eve-backup danh-sach   xem các bản đang có
#   eve-backup lich        chạy lúc 02:00 hằng ngày, lỡ giờ thì chạy bù (mặc định)
set -euo pipefail

STATE=/trang-thai
HOUR="${BACKUP_HOUR:-02:00}"
restic() { command restic --no-cache --quiet "$@"; }

now() { date +%s; }
note() { echo "$(date '+%F %T') $*"; }

save_state() { # $1: lỗi, rỗng nghĩa là thành công
  local ok
  [[ -z "$1" ]] && now > "$STATE/ok.tmp" && mv "$STATE/ok.tmp" "$STATE/ok"
  ok="$(cat "$STATE/ok" 2>/dev/null || echo 0)"
  printf '{"last_success": %s, "last_run": %s, "error": "%s"}\n' "$ok" "$(now)" "$1" > "$STATE/backup.json.tmp"
  mv "$STATE/backup.json.tmp" "$STATE/backup.json"
}

run() {
  if ! restic cat config > /dev/null; then
    note "LỖI: không mở được kho backup. Kiểm tra thư mục đích, mật khẩu, lệnh khoi-tao."
    save_state "khong-mo-duoc-kho"
    return 1
  fi
  # Máy bị tắt giữa chừng để lại khoá cũ. Lệnh này chỉ gỡ khoá không còn ai dùng.
  restic unlock || true
  if restic backup --host evesystem --tag du-lieu --stdin-from-command --stdin-filename evesystem.dump \
       -- pg_dump --format=custom --no-password \
     && restic backup --host evesystem --tag anh /anh \
     && restic forget --host evesystem --group-by host,tags --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune; then
    save_state ""
    note "Backup xong"
  else
    note "LỖI: backup không thành công"
    save_state "backup-loi"
    return 1
  fi
}

schedule() {
  trap 'exit 0' TERM INT
  local slot last wait
  note "Lịch backup hằng ngày lúc $HOUR"
  while true; do
    slot="$(date -d "today $HOUR" +%s)"
    (( $(now) < slot )) && slot="$(date -d "yesterday $HOUR" +%s)"
    last="$(cat "$STATE/ok" 2>/dev/null || echo 0)"
    wait=300
    if (( last < slot )); then
      run || wait=1800
    fi
    sleep "$wait" & wait $!
  done
}

case "${1:-lich}" in
  khoi-tao) command restic --no-cache init ;;
  chay) run ;;
  danh-sach) command restic --no-cache snapshots ;;
  lich) schedule ;;
  restic) shift; command restic --no-cache "$@" ;;
  *) echo "Lệnh không có: $1" >&2; exit 2 ;;
esac
