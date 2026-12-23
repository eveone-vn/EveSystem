#!/usr/bin/env bash
# Khoá phiên bản kèm mã băm cho mọi thư viện Python. Cần công cụ uv.
set -euo pipefail
cd "$(dirname "$0")/../app"
opts=(--quiet --generate-hashes --python-version 3.13 --python-platform x86_64-manylinux_2_28 --custom-compile-command scripts/khoa-thu-vien.sh)
uv pip compile "${opts[@]}" requirements.in -o requirements.txt
uv pip compile "${opts[@]}" requirements-dev.in -o requirements-dev.txt
