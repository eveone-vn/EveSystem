#!/usr/bin/env bash
# Quét lỗ hổng đã công bố trong các image đang dùng. Chỉ cần Docker.
# Không đạt khi có lỗ hổng mức HIGH, CRITICAL đã có bản vá mà chưa cập nhật.
# Lỗ hổng tạm chấp nhận kèm lý do, ngày hết hạn nằm trong .trivyignore.yaml.
set -euo pipefail
cd "$(dirname "$0")/.."

TRIVY=aquasec/trivy:0.76.2@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb
IMAGES=(app backup caddy postgres prometheus snmp-exporter blackbox-exporter)
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
FILES=(-f compose.yaml)
[[ -n "${EVE_COMPOSE_EXTRA:-}" ]] && FILES+=(-f "$EVE_COMPOSE_EXTRA")
# Chỉ dùng khi máy phải đi qua proxy.
read -ra RUN_OPTS <<< "${EVE_RUN_OPTS:-}"

# Dựng image không cần giá trị thật trong .env.
grep -oE '\$\{[A-Z_]+:\?' compose.yaml | grep -oE '[A-Z_]+' | sort -u | sed 's/$/=khong-dung/' > "$WORK/env"
docker compose --progress quiet --env-file "$WORK/env" "${FILES[@]}" build

mkdir "$WORK/cache" "$WORK/image"
trivy() { docker run --rm --user "$(id -u):$(id -g)" -v "$WORK:/viec" -v "$PWD/.trivyignore.yaml:/bo-qua.yaml:ro" "${RUN_OPTS[@]}" "$TRIVY" --cache-dir /viec/cache --quiet "$@"; }
trivy image --download-db-only

scan() {
  docker save "evesystem-$1:${EVE_TAG:-dev}" -o "$WORK/image/$1.tar"
  # Chạy song song nên mỗi lượt dùng bản sao riêng của danh mục lỗ hổng.
  cp -R "$WORK/cache" "$WORK/cache-$1"
  trivy --cache-dir "/viec/cache-$1" image --skip-db-update --input "/viec/image/$1.tar" --scanners vuln \
    --severity HIGH,CRITICAL --ignore-unfixed --ignorefile /bo-qua.yaml --exit-code 1 > "$WORK/$1.log" 2>&1
}
declare -A pids
for name in "${IMAGES[@]}"; do scan "$name" & pids[$name]=$!; done
failed=0
for name in "${IMAGES[@]}"; do
  if wait "${pids[$name]}"; then echo "ĐẠT       evesystem-$name"; else echo "KHÔNG ĐẠT evesystem-$name"; cat "$WORK/$name.log"; failed=1; fi
done
exit "$failed"
