#!/usr/bin/env bash
# Kiểm tra code: lỗi viết code, kiểm thử tự động, lỗ hổng thư viện, mật khẩu bị lộ.
# Chỉ cần Docker. GitHub chạy đúng file này mỗi lần đưa code lên.
set -uo pipefail
cd "$(dirname "$0")/.."

POSTGRES=postgres:18.7-trixie@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579
GITLEAKS=zricethezav/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
IMAGE=evesystem-kiem-tra
NET="eve-kiem-tra-$$"
LOGS="$(mktemp -d)"
# Hai biến dưới chỉ dùng khi máy phải đi qua proxy.
read -ra BUILD_OPTS <<< "${EVE_BUILD_OPTS:-}"
read -ra RUN_OPTS <<< "${EVE_RUN_OPTS:-}"

cleanup() { docker rm -f "$NET-db" > /dev/null 2>&1; docker network rm "$NET" > /dev/null 2>&1; rm -rf "$LOGS"; }
trap cleanup EXIT

docker build --quiet "${BUILD_OPTS[@]}" --target kiem-tra -t "$IMAGE" -f docker/app/Dockerfile app > /dev/null || exit 1
docker network create "$NET" > /dev/null
docker run -d --name "$NET-db" --network "$NET" --tmpfs /var/lib/postgresql -e POSTGRES_PASSWORD=chi-de-thu "$POSTGRES" > /dev/null || exit 1

viet_code() {
  docker run --rm -v "$PWD/docker/trinh-duyet:/app/trinh-duyet:ro" "$IMAGE" sh -c '/cong-cu/bin/ruff check --no-cache . && /cong-cu/bin/ruff format --no-cache --check .'
}

# Bộ quét là phần riêng, giấy phép riêng: hai bên không được import code của nhau.
bo_quet() {
  docker run --rm -v "$PWD/bo-quet:/bo-quet:ro" -v "$PWD/app:/ung-dung:ro" -w /bo-quet -e PYTHONDONTWRITEBYTECODE=1 "$IMAGE" sh -c '
    /cong-cu/bin/ruff check --no-cache . && /cong-cu/bin/ruff format --no-cache --check . \
      && ! grep -rnE "^ *(from|import) +scanner" --include="*.py" /ung-dung \
      && python -m unittest discover -t . -s scanner'
}

kiem_thu() {
  for _ in $(seq 60); do docker exec "$NET-db" pg_isready -q -h 127.0.0.1 && break; sleep 0.5; done
  docker run --rm --network "$NET" --tmpfs /srv/static:mode=1777 -v "$PWD/docker:/docker:ro" \
    -e DJANGO_SECRET_KEY="$(openssl rand -hex 32)" -e CHAT_SECRET="$(openssl rand -hex 32)" -e EVE_HOST=eve.internal \
    -e DB_HOST="$NET-db" -e DB_NAME=postgres -e DB_USER=postgres -e DB_PASSWORD=chi-de-thu \
    "$IMAGE" sh -c 'python manage.py makemigrations --check --dry-run && python manage.py check --deploy --fail-level WARNING \
      && python manage.py collectstatic --noinput -v 0 && python -W error::DeprecationWarning manage.py test'
}

# CVE-2026-137940: lỗi nằm ở ImageMath của Pillow 13.0.0, chưa có bản vá trên PyPI.
# EveSystem không dùng ImageMath, chỉ mở ảnh JPEG. Có 13.1.0 thì nâng cấp rồi xoá dòng bỏ qua này.
lo_hong() {
  docker run --rm --tmpfs /tmp "${RUN_OPTS[@]}" -e HOME=/tmp "$IMAGE" \
    /cong-cu/bin/pip-audit --disable-pip --require-hashes --progress-spinner off --ignore-vuln CVE-2026-137940 -r requirements.txt -r requirements-dev.txt
}

lo_mat_khau() {
  docker run --rm -v "$PWD:/repo:ro" "$GITLEAKS" git /repo --no-banner --redact \
    && docker run --rm -v "$PWD:/repo:ro" "$GITLEAKS" dir /repo --no-banner --redact
}

declare -A pids
for step in viet_code bo_quet kiem_thu lo_hong lo_mat_khau; do
  "$step" > "$LOGS/$step" 2>&1 & pids[$step]=$!
done
failed=0
for step in viet_code bo_quet kiem_thu lo_hong lo_mat_khau; do
  if wait "${pids[$step]}"; then echo "ĐẠT       $step"; tail -n 3 "$LOGS/$step" | sed 's/^/          /'
  else echo "KHÔNG ĐẠT $step"; cat "$LOGS/$step"; failed=1; fi
done
exit "$failed"
