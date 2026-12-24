#!/usr/bin/env bash
# Cài agent của EveSystem trên @@TEN_MAY@@. Chạy lại nhiều lần cũng không sao.
# Agent là node_exporter, chỉ đọc số liệu, chỉ trả lời EveSystem (@@EVE_IP@@).
set -euo pipefail
cd "$(dirname "$0")"

EVE_IP='@@EVE_IP@@'
VERSION=1.13.1
PORT=9100
ACCOUNT=eve-agent
PROGRAM=/usr/local/bin/evesystem-agent
CONFIG=/etc/evesystem-agent
SERVICE=evesystem-agent

say() { echo "[EveSystem] $*"; }
stop() { echo "[EveSystem] LỖI: $*" >&2; exit 1; }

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

[[ $EUID -eq 0 ]] || stop "phải chạy bằng quyền root: sudo bash cai-dat.sh"
[[ -d /run/systemd/system ]] || stop "máy này không dùng systemd"
for name in web-config.yml agent.crt ca.crt; do [[ -f $name ]] || stop "thiếu file $name, giải nén lại bộ cài"; done
[[ -f agent.key || -f $CONFIG/agent.key ]] || stop "thiếu file agent.key, tải lại bộ cài trong EveSystem"

case "$(uname -m)" in
  x86_64) MACHINE=amd64 HASH=5c00c5234f1ee45900b25539a5a0ab82146a098c15c16a4ec3bc855b597a6477 ;;
  aarch64) MACHINE=arm64 HASH=96d82b3b261803f89815b325601cbbc58f49cd8265617bfde1527211934bdd48 ;;
  *) stop "chưa hỗ trợ CPU $(uname -m)" ;;
esac
PACK="node_exporter-$VERSION.linux-$MACHINE.tar.gz"
URL="https://github.com/prometheus/node_exporter/releases/download/v$VERSION/$PACK"

systemctl stop "$SERVICE" 2> /dev/null || true
if ss -Hltn "sport = :$PORT" | grep -q .; then stop "cổng $PORT đang có chương trình khác dùng. Xem bằng lệnh: sudo ss -ltnp 'sport = :$PORT'"; fi

if [[ ! -f $PACK ]]; then
  say "Đang tải $PACK từ GitHub"
  if command -v curl > /dev/null; then curl -fsSL --retry 2 -o "$PACK.tam" "$URL" || true
  elif command -v wget > /dev/null; then wget -q -O "$PACK.tam" "$URL" || true; fi
  [[ -s $PACK.tam ]] || stop "không tải được. Tải file này bằng máy khác, chép vào cùng thư mục với script rồi chạy lại: $URL"
  mv "$PACK.tam" "$PACK"
fi
if ! sha256sum --quiet --check --status <<< "$HASH  $PACK"; then
  rm -f "$PACK"
  stop "file $PACK không đúng bản gốc nên đã xoá. Chạy lại để tải bản mới"
fi

say "Đang chép chương trình, chứng chỉ"
id "$ACCOUNT" > /dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$ACCOUNT"
tar -xzf "$PACK" --no-same-owner --strip-components 1 "${PACK%.tar.gz}/node_exporter"
install -m 755 node_exporter "$PROGRAM"
rm -f node_exporter
install -d -m 750 -g "$ACCOUNT" "$CONFIG"
install -m 640 -g "$ACCOUNT" web-config.yml agent.crt ca.crt "$CONFIG"
if [[ -f agent.key ]]; then install -m 640 -g "$ACCOUNT" agent.key "$CONFIG"; fi

# IPAddressAllow: systemd chặn mọi IP khác, kể cả khi máy không bật tường lửa.
cat > "/etc/systemd/system/$SERVICE.service" << UNIT
[Unit]
Description=EveSystem agent (node_exporter)
After=network-online.target
Wants=network-online.target

[Service]
User=$ACCOUNT
ExecStart=$PROGRAM --web.listen-address=:$PORT --web.config.file=$CONFIG/web-config.yml --web.disable-exporter-metrics --collector.disable-defaults --collector.cpu --collector.meminfo --collector.filesystem --collector.netdev --collector.netclass --collector.stat --collector.os --collector.netdev.device-exclude=^(lo|veth.*|docker.*|br-.*|virbr.*|cali.*|flannel.*|cni.*|tap.*|fwbr.*|fwpr.*|fwln.*)\$\$ --collector.netclass.ignored-devices=^(lo|veth.*|docker.*|br-.*|virbr.*|cali.*|flannel.*|cni.*|tap.*|fwbr.*|fwpr.*|fwln.*)\$\$
Restart=on-failure
RestartSec=5
IPAddressDeny=any
IPAddressAllow=$EVE_IP
NoNewPrivileges=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK
RestrictNamespaces=yes
RestrictRealtime=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
SystemCallFilter=@system-service
SystemCallArchitectures=native

[Install]
WantedBy=multi-user.target
UNIT

close_port
if command -v ufw > /dev/null && ufw status | grep -q '^Status: active'; then
  say "Đang mở cổng $PORT trên ufw, chỉ cho $EVE_IP"
  ufw allow proto tcp from "$EVE_IP" to any port "$PORT" comment 'EveSystem agent' > /dev/null
elif command -v firewall-cmd > /dev/null && firewall-cmd --state > /dev/null 2>&1; then
  say "Đang mở cổng $PORT trên firewalld, chỉ cho $EVE_IP"
  family=ipv4; [[ $EVE_IP == *:* ]] && family=ipv6
  rule="rule family=$family source address=$EVE_IP port port=$PORT protocol=tcp accept"
  firewall-cmd --permanent --add-rich-rule="$rule" > /dev/null
  firewall-cmd --reload > /dev/null
else
  say "Máy không bật ufw, firewalld. Agent vẫn chỉ trả lời $EVE_IP"
fi

systemctl daemon-reload
systemctl enable --quiet "$SERVICE"
systemctl restart "$SERVICE"
for _ in $(seq 15); do
  sleep 1
  if ss -Hltn "sport = :$PORT" | grep -q .; then ready=1; break; fi
done
[[ ${ready:-} ]] || stop "agent chưa chạy. Xem lý do: sudo journalctl -u $SERVICE -n 20"

# Khoá riêng đã nằm trong thư mục có phân quyền, không để lại bản ở thư mục giải nén.
rm -f agent.key
say "Xong. Xoá bộ cài vừa tải, quay lại EveSystem bấm Thử kết nối."
