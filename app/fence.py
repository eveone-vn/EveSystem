"""Hàng rào mạng của một container: đặt luật bằng quyền root, xong bỏ hết quyền rồi mới chạy.

Docker Compose không chặn được đường từ container ra mạng nội bộ. Dùng cho container chỉ cần gọi ra
Internet: chương trình bên trong có bị chiếm thì cũng không tới được thiết bị, máy chủ, máy tính nào
trong công ty. Không đặt được luật thì không chạy.

FENCE_USER là "uid:gid" khi chương trình phải chạy bằng tài khoản khác 10001.

    FENCE_PORTS="443 465" FENCE_ALLOW="postgres:5432" python fence.py python -m chuong_trinh
"""

import ipaddress
import os
import socket
import struct
import subprocess
import sys
from pathlib import Path

USER = "10001:10001"
# IP nội bộ, IP dành riêng. Gồm cả địa chỉ của chính VM trong mạng Docker.
INSIDE = (
    "0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, "
    "192.0.0.0/24, 192.168.0.0/16, 198.18.0.0/15, 224.0.0.0/3"
)
TABLE = """table inet eve
delete table inet eve
table inet eve {{
  chain ra {{
    type filter hook output priority filter; policy drop;
    oif "lo" accept
    ct state established,related accept
{allowed}
    ip daddr {{ {inside} }} counter reject
{ports}
    counter reject
  }}
}}
"""


def networks(routes):
    """Các mạng nối thẳng, đọc từ /proc/net/route."""
    for line in routes.splitlines()[1:]:
        _, start, gateway, _, _, _, _, mask = line.split()[:8]
        if gateway == "00000000" and mask != "00000000":
            address, size = (
                socket.inet_ntoa(struct.pack("<L", int(value, 16))) for value in (start, mask)
            )
            yield ipaddress.ip_network(f"{address}/{size}")


def _port(text):
    if not text.isascii() or not text.isdigit() or not 0 < int(text) < 65536:
        raise ValueError(text)
    return int(text)


def places(text, routes):
    """(nơi đến, cổng) từ danh sách "nơi:cổng". Container có thể đổi IP nên tên thì cho cả mạng."""
    for item in text.split():
        host, _, port = item.rpartition(":")
        try:
            yield ipaddress.IPv4Address(host), _port(port)
            continue
        except ValueError:
            port = _port(port)
        address = ipaddress.ip_address(socket.gethostbyname(host))
        joined = [net for net in networks(routes) if address in net]
        if not joined:
            raise ValueError(f"{host} không nằm trong mạng nối thẳng")
        yield joined[0], port


def rules(ports, allow, routes):
    allowed = [f"    ip daddr {to} tcp dport {port} accept" for to, port in places(allow, routes)]
    numbers = ", ".join(str(_port(port)) for port in ports.split())
    out = f"    ip protocol tcp tcp dport {{ {numbers} }} accept" if numbers else ""
    return TABLE.format(allowed="\n".join(allowed), inside=INSIDE, ports=out)


def owner(text):
    """(uid, gid). Không nhận root, chương trình bên trong phải là tài khoản thường."""
    uid, _, gid = text.partition(":")
    if not all(item.isascii() and item.isdigit() and int(item) > 0 for item in (uid, gid)):
        raise ValueError(text)
    return uid, gid


def main(command):
    environ = os.environ
    try:
        uid, gid = owner(environ.get("FENCE_USER", USER))
        text = rules(
            environ.get("FENCE_PORTS", ""),
            environ.get("FENCE_ALLOW", ""),
            Path("/proc/net/route").read_text(),
        )
    except (ValueError, OSError) as problem:
        sys.exit(f"Không đặt được hàng rào mạng, xem FENCE_*, EVE_OLLAMA: {problem!r}")
    subprocess.run(["/usr/sbin/nft", "-f", "-"], input=text.encode(), check=True)
    drop = ["--reuid", uid, "--regid", gid, "--clear-groups", "--no-new-privs"]
    drop += ["--inh-caps=-all", "--bounding-set=-all"]
    os.execv("/usr/bin/setpriv", ["setpriv", *drop, *command])  # noqa: S606


if __name__ == "__main__":
    main(sys.argv[1:])
