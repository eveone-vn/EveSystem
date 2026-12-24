#!/usr/bin/env bash
# Gỡ agent của EveSystem khỏi máy này.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Phải chạy bằng quyền root: sudo bash go-bo.sh" >&2; exit 1; }

# Bỏ quy tắc cũ của EveSystem trên tường lửa, kể cả khi IP đã đổi.
close_port() {
  local rule number
  if command -v ufw > /dev/null; then
    while number="$(ufw status numbered | sed -n 's/^\[ *\([0-9]*\)\].*# EveSystem agent *$/\1/p' | head -n 1)" && [[ $number ]]; do
      ufw --force delete "$number" > /dev/null
    done
  fi
  if command -v firewall-cmd > /dev/null && firewall-cmd --state > /dev/null 2>&1; then
    firewall-cmd --permanent --list-rich-rules | { grep 'port="9100"' || true; } | while read -r rule; do
      firewall-cmd --permanent --remove-rich-rule="$rule" > /dev/null
    done
    firewall-cmd --reload > /dev/null
  fi
}

systemctl disable --now evesystem-agent 2> /dev/null || true
rm -f /etc/systemd/system/evesystem-agent.service
systemctl daemon-reload
rm -rf /usr/local/bin/evesystem-agent /etc/evesystem-agent
if id eve-agent > /dev/null 2>&1; then userdel eve-agent; fi
close_port
echo "[EveSystem] Đã gỡ agent, xoá chứng chỉ, đóng cổng tường lửa."
