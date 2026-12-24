#!/usr/bin/env bash
# Khôi phục EveSystem từ kho backup, dùng được trên VM đang chạy hoặc VM mới.
#   scripts/khoi-phuc.sh                 khôi phục bản hằng ngày mới nhất
#   scripts/khoi-phuc.sh <mã>            khôi phục đúng bản này, xem mã bằng: eve-backup danh-sach
#   scripts/khoi-phuc.sh --thu           thử khôi phục vào chỗ tạm, không đụng dữ liệu đang dùng
#   --dong-y                             không hỏi lại
#   --bo-qua-backup-truoc                không giữ lại dữ liệu hiện tại, chỉ dùng khi dữ liệu đó đã hỏng
set -euo pipefail
cd "$(dirname "$0")/.."

trial=0 agreed=0 keep=1 wanted=""
for arg in "$@"; do
  case "$arg" in
    --thu) trial=1 ;;
    --dong-y) agreed=1 ;;
    --bo-qua-backup-truoc) keep=0 ;;
    -*) echo "Không có lựa chọn $arg" >&2; exit 2 ;;
    *) wanted="$arg" ;;
  esac
done
[[ "$wanted" =~ ^[0-9a-f]*$ ]] || { echo "Mã bản backup chỉ gồm số, chữ a tới f" >&2; exit 2; }

ENV_FILE="${EVE_ENV_FILE:-.env}"
[[ -r "$ENV_FILE" ]] || { echo "Không đọc được file $ENV_FILE. Chạy scripts/tao-env.sh trước." >&2; exit 1; }
PROJECT="${EVE_PROJECT:-evesystem}"
FILES=(-f compose.yaml)
[[ -n "${EVE_COMPOSE_EXTRA:-}" ]] && FILES+=(-f "$EVE_COMPOSE_EXTRA")
compose() { docker compose --progress quiet -p "$1" --env-file "$ENV_FILE" "${FILES[@]}" "${@:2}"; }
TARGET="$PROJECT"
(( trial )) && TARGET="$PROJECT-thu-khoi-phuc"
dc() { compose "$TARGET" "$@"; }
# Không cho lệnh con đọc bàn phím, để câu trả lời xác nhận không bị nuốt mất.
from_pipe() { dc run --rm --no-deps -T "$@"; }
one_off() { from_pipe "$@" < /dev/null; }
manage() { one_off web python manage.py "$@"; }

stopped=0
finish() {
  local code=$?
  if (( trial )); then
    dc down -v --timeout 5 > /dev/null 2>&1 || true
  elif (( code && stopped )); then
    echo "LỖI: khôi phục không thành công. Đang mở lại hệ thống." >&2
    dc up -d > /dev/null 2>&1 || true
  fi
  exit "$code"
}
trap finish EXIT

echo "1/6 Tìm bản backup"
dc build --quiet
read -r data photos files secrets when < <(one_off backup chon "$wanted") || true
[[ -n "${when:-}" ]] || { echo "Không mở được kho backup hoặc không có bản này. Kiểm tra EVE_BACKUP_DIR, RESTIC_PASSWORD trong $ENV_FILE." >&2; exit 1; }
echo "    Bản $data, lúc $when"

if (( ! trial && ! agreed )); then
  echo
  echo "CẢNH BÁO: dữ liệu hiện tại sẽ được thay bằng dữ liệu lúc $when."
  echo "Mọi việc ghi sau thời điểm đó sẽ mất. EveSystem ngừng vài phút trong lúc khôi phục."
  read -r -p "Gõ KHOI PHUC để tiếp tục: " answer
  [[ "$answer" == "KHOI PHUC" ]] || { echo "Đã huỷ, chưa thay đổi gì."; exit 1; }
fi

echo "2/6 Chuẩn bị cơ sở dữ liệu"
dc up -d --wait --quiet-pull postgres > /dev/null 2>&1
if (( ! trial )); then
  has_data="$(dc exec -T postgres psql -U postgres -d evesystem -tAc "SELECT to_regclass('public.audit_auditevent') IS NOT NULL")"
  if [[ "$has_data" == t ]] && (( keep )); then
    echo "    Giữ lại dữ liệu hiện tại thành một bản backup riêng"
    one_off backup truoc-khoi-phuc || { echo "Chưa giữ lại được dữ liệu hiện tại nên dừng ở đây, chưa thay đổi gì." >&2; exit 1; }
  fi
  stopped=1
  dc stop caddy web cong doc-cau-hinh theo-doi chay-lenh worker canh-bao gui-tin tro-ly chep-nas chep-drive backup > /dev/null 2>&1
else
  one_off backup kiem-tra-kho
fi

echo "3/6 Nạp ảnh, bản ghi phiên"
if [[ "$photos" != "-" ]]; then
  one_off backup xuat-anh "$photos" | from_pipe web tar --extract --no-same-owner --strip-components=1 --directory /srv/media
fi
if [[ "$files" != "-" ]]; then
  one_off backup xuat-tep "$files" | from_pipe cong tar --extract --no-same-owner --strip-components=1 --directory /srv/cong
fi

echo "4/6 Nạp cơ sở dữ liệu"
# shellcheck disable=SC1090
owner_password="$(source "$ENV_FILE" && echo "$DB_OWNER_PASSWORD")"
PGPASSWORD="$owner_password" one_off -e PGUSER=eve_owner -e PGPASSWORD backup nap-du-lieu "$data"
one_off khoi-tao > /dev/null

echo "5/6 Nạp kho mật khẩu thiết bị"
dc up -d --wait --quiet-pull openbao > /dev/null 2>&1 || { echo "Kho mật khẩu không mở được, kiểm tra BAO_SEAL_KEY trong $ENV_FILE." >&2; exit 1; }
case "$secrets" in
  -) echo "    Bản backup này chưa có kho mật khẩu" ;;
  khac-khoa)
    echo "    CẢNH BÁO: kho mật khẩu trong backup dùng khoá khác với BAO_SEAL_KEY trên máy này nên chưa nạp."
    echo "    Có khoá cũ thì chạy scripts/khoa-kho.sh nap rồi khôi phục lại. Mất khoá thì nhập lại mật khẩu từng thiết bị."
    ;;
  *) one_off backup xuat-kho "$secrets" | from_pipe kho-cau-hinh python -m vault.setup nap > /dev/null ;;
esac
one_off kho-cau-hinh > /dev/null

echo "6/6 Kiểm tra"
if (( trial )); then
  manage sau_khoi_phuc
  [[ "$secrets" == khac-khoa ]] || one_off cong python manage.py kiem_tra_kho
  if grep -qx web <<< "$(compose "$PROJECT" ps --status running --services)"; then
    compose "$PROJECT" exec -T web python manage.py ghi_khoi_phuc --thu "$data" "$when"
  fi
  echo "ĐẠT: bản backup lúc $when khôi phục được. Dữ liệu đang dùng không thay đổi."
else
  manage sau_khoi_phuc --xoa-phien
  one_off cong python manage.py kiem_tra_kho --danh-dau
  manage ghi_khoi_phuc "$data" "$when"
  # Docker đôi khi chưa kịp trả cổng 443 vừa dùng, thử lại một lần trước khi coi là lỗi.
  dc up -d --wait || { echo "    Chưa mở được hệ thống, thử lại sau 5 giây"; sleep 5; dc up -d --wait; }
  echo "XONG: EveSystem đã chạy lại với dữ liệu lúc $when. Đăng nhập lại để dùng."
fi
