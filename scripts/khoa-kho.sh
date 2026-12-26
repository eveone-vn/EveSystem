#!/usr/bin/env bash
# Khoá mở kho mật khẩu thiết bị (BAO_SEAL_KEY). Mất cả ba bản của khoá là mất mọi mật khẩu trong kho.
#   scripts/khoa-kho.sh tao        thêm khoá vào .env nếu chưa có, chạy lại không đổi khoá. Chạy lại mỗi lần cập nhật
#                                  bản mới hoặc đổi DJANGO_SECRET_KEY để mỗi container có đủ khoá, mật khẩu riêng
#   scripts/khoa-kho.sh hien       hiện khoá để cất vào trình quản lý mật khẩu, in ra giấy
#   scripts/khoa-kho.sh kiem-tra   nhập bản đang cất, chỉ báo đúng hay sai, không hiện khoá
#   scripts/khoa-kho.sh nap        VM mới: nhập khoá của VM cũ, sau đó mới chạy khoi-phuc.sh
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${EVE_ENV_FILE:-.env}"
PROJECT="${EVE_PROJECT:-evesystem}"
# Container có tài khoản cơ sở dữ liệu riêng, xem app/core/dbroles.py.
ROLES="RUN CONG DOC THEO_DOI CHEP NEN CANH_BAO GUI_TIN TRO_LY"
[[ -w "$ENV_FILE" ]] || { echo "Không ghi được file $ENV_FILE. Chạy scripts/tao-env.sh trước." >&2; exit 1; }
umask 077

current() { sed -n 's/^BAO_SEAL_KEY=//p' "$ENV_FILE"; }
# Mật khẩu của từng container sinh từ khoá, nhờ vậy VM mới chỉ cần đúng khoá là dùng lại được kho cũ.
# printf là lệnh có sẵn của bash nên khoá không hiện trong danh sách tiến trình.
derive() { printf '%s:%s' "$1" "$2" | sha256sum | cut -c1-"$3"; }
# Chuỗi hex thành byte. Chỉ dùng lệnh có sẵn của bash, cùng lý do như trên.
raw() { local at; for (( at = 0; at < ${#1}; at += 2 )); do printf "\\x${1:at:2}"; done; }
padded() { # $1: khoá dạng hex, $2: byte đệm của HMAC
  local at hex
  hex="$1$(printf '0%.0s' $(seq $(( 128 - ${#1} ))))"
  for (( at = 0; at < 128; at += 2 )); do printf '%02x' $(( 16#${hex:at:2} ^ $2 )); done
}
digest() { sha256sum | cut -c1-64; }
# Khoá con sinh từ DJANGO_SECRET_KEY, đúng bằng salted_hmac của Django, nên dữ liệu đã mã hoá từ bản trước vẫn mở được.
split_key() { # $1: tên khoá con, $2: giá trị
  local main key
  main="$(sed -n 's/^DJANGO_SECRET_KEY=//p' "$ENV_FILE")"
  key="$(printf '%s%s' "$1" "$main" | digest)"
  { raw "$(padded "$key" 0x5c)"; raw "$({ raw "$(padded "$key" 0x36)"; printf '%s' "$2"; } | digest)"; } | digest
}
write() { # $1: khoá
  local draft="$ENV_FILE.tam" part name
  grep -vE "^(BAO_|KHOA_|DB_($(tr ' ' '|' <<< "$ROLES"))_PASSWORD=)" "$ENV_FILE" > "$draft"
  {
    echo "BAO_SEAL_KEY=$1"
    echo "BAO_KEY_ID=$(derive "$1" ma-khoa 16)"
    for part in cau-hinh:SETUP web:WEB cong:CONG canh-bao:CANH_BAO doc:DOC chay:CHAY backup:BACKUP chep-nas:CHEP_NAS chep-drive:CHEP_DRIVE tro-chuyen:TRO_CHUYEN; do
      name="${part#*:}"
      echo "BAO_${name}_SECRET=$(derive "$1" "${part%:*}" 64)"
    done
    # Mật khẩu cơ sở dữ liệu của từng container, sinh từ khoá để .env của bản cũ không phải thêm gì bằng tay.
    for name in $ROLES; do
      part="${name,,}-db"
      [[ "$name" == RUN ]] && part=chay-db
      echo "DB_${name}_PASSWORD=$(derive "$1" "${part//_/-}" 64)"
    done
    # Khoá của từng loại dữ liệu đã mã hoá, giao cho đúng container phải mở loại đó.
    for part in channel:KENH_GUI snmp:SNMP agent:AGENT greenbone:GREENBONE; do
      echo "KHOA_${part#*:}=$(split_key "eve.${part%:*}-key" v1:)"
    done
    echo "KHOA_CONG_AI=$(split_key eve.ai-vault v1)"
  } >> "$draft"
  # Chép đè nội dung, giữ nguyên chủ sở hữu, quyền của file.
  cat "$draft" > "$ENV_FILE"
  rm "$draft"
}
# Chép từ giấy thường có dấu cách, dấu gạch, chữ hoa.
ask() {
  local typed
  read -r -s -p "$1" typed
  echo >&2
  tr -d ' \r\t-' <<< "$typed" | tr '[:upper:]' '[:lower:]'
}

case "${1:-}" in
  tao)
    if [[ -n "$(current)" ]]; then
      # Bản mới thêm container thì có thêm mật khẩu sinh từ khoá, ghi lại cho đủ.
      write "$(current)"
      echo "Đã có khoá mở kho, giữ nguyên khoá."
    else
      write "$(openssl rand -hex 32)"
      echo "Đã tạo khoá mở kho. Chạy scripts/khoa-kho.sh hien để cất thêm hai bản ở ngoài VM."
    fi
    ;;
  hien)
    [[ -n "$(current)" ]] || { echo "Chưa có khoá. Chạy scripts/khoa-kho.sh tao trước." >&2; exit 1; }
    echo "Ai có khoá này kèm bản backup thì đọc được mọi mật khẩu thiết bị. Chỉ xem khi không có người khác."
    read -r -p "Gõ HIEN để tiếp tục: " answer
    [[ "$answer" == HIEN ]] || { echo "Đã huỷ."; exit 1; }
    echo
    current | fold -w 32 | sed 's/..../& /g'
    echo
    echo "Cất một bản trong trình quản lý mật khẩu, một bản in để tủ khoá. Cất xong chạy: clear"
    ;;
  kiem-tra)
    typed="$(ask "Dán hoặc gõ bản khoá đang cất, chữ không hiện ra: ")"
    if [[ "$typed" == "$(current)" ]]; then
      echo "ĐÚNG: bản đang cất mở được kho."
    else
      echo "SAI: bản đang cất không khớp. Cất lại bằng scripts/khoa-kho.sh hien." >&2
      exit 1
    fi
    ;;
  nap)
    typed="$(ask "Dán hoặc gõ khoá của VM cũ, chữ không hiện ra: ")"
    [[ "$typed" =~ ^[0-9a-f]{64}$ ]] || { echo "Khoá phải đủ 64 ký tự, chỉ gồm số, chữ a tới f." >&2; exit 1; }
    [[ "$typed" == "$(current)" ]] && { echo "Khoá này đang dùng rồi."; exit 0; }
    if docker volume inspect "${PROJECT}_kho-data" > /dev/null 2>&1; then
      echo "CẢNH BÁO: mọi mật khẩu thiết bị đang có trong kho của VM này sẽ mất. VM mới cài thì kho đang trống."
      read -r -p "Gõ THAY KHOA để tiếp tục: " answer
      [[ "$answer" == "THAY KHOA" ]] || { echo "Đã huỷ, chưa thay đổi gì."; exit 1; }
      docker ps -aq --filter "volume=${PROJECT}_kho-data" | xargs -r docker rm -f > /dev/null
      docker volume rm "${PROJECT}_kho-data" > /dev/null
    fi
    write "$typed"
    echo "Đã nạp khoá. Chạy scripts/khoi-phuc.sh để lấy lại mật khẩu thiết bị từ backup."
    ;;
  *) sed -n '2,8p' "$0" | cut -c3-; exit 2 ;;
esac
