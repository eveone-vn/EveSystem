#!/usr/bin/env bash
# Gắn tag, tạo release cho phiên bản mới nhất ghi trong CHANGELOG.md.
# GitHub chạy file này trên nhánh main sau khi mọi phần kiểm tra đều đạt.
# Phiên bản đã có tag thì không làm gì, tag cũ không bao giờ bị đổi.
set -euo pipefail
cd "$(dirname "$0")/.."

loi() { echo "::error title=Chưa gắn được tag::$1"; exit 1; }

dong="$(grep -m1 '^## ' CHANGELOG.md || true)"
[[ "$dong" =~ ^##\ (v[0-9]+\.[0-9]+\.[0-9]+)\ -\ [0-9]{2}/[0-9]{2}/[0-9]{4}$ ]] \
  || loi "Mục đầu tiên trong CHANGELOG.md phải có dạng '## v0.1.1 - 31/12/2026', đang là '$dong'"
ban="${BASH_REMATCH[1]}"
grep -qxF "VERSION = \"${ban#v}\"" app/eve/__init__.py \
  || loi "Mã phiên bản hiện trên menu (app/eve/__init__.py) khác $ban trong CHANGELOG.md"

da_co="$(gh api "repos/$GITHUB_REPOSITORY/git/matching-refs/tags/v" --paginate --jq '.[].ref | ltrimstr("refs/tags/")')"

if grep -qxF "$ban" <<< "$da_co"; then
  ma="$(gh api "repos/$GITHUB_REPOSITORY/commits/$ban" --jq .sha)"
  git diff --quiet "$ma" HEAD -- app docker compose.yaml \
    || loi "Code đã đổi so với $ban nhưng CHANGELOG.md chưa có mục cho phiên bản mới"
  echo "$ban đã có tag, code không đổi, không cần gắn thêm."
  exit 0
fi

moi_nhat="$(printf '%s\n%s\n' "$da_co" "$ban" | sort -V | tail -n 1)"
[ "$moi_nhat" = "$ban" ] || loi "$ban nhỏ hơn phiên bản đã phát hành $moi_nhat"

ghi_chu="$(awk '/^## /{n++; next} n==1' CHANGELOG.md)"
[[ "$ghi_chu" =~ [^[:space:]] ]] || loi "Mục $ban trong CHANGELOG.md chưa có nội dung"

gh release create "$ban" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" --title "$ban" --notes "$ghi_chu" --latest
echo "::notice::Đã gắn tag $ban vào $GITHUB_SHA"
