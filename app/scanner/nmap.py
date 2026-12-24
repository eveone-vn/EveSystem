"""Câu lệnh nmap được phép chạy, viết sẵn ở đây. Bên gọi chỉ chọn kiểu, đưa danh sách IP."""

import ipaddress
import re
import xml.etree.ElementTree as ET
from pathlib import Path

# Chỉ các script nmap xếp vào nhóm safe hoặc version. Không có brute, dos, exploit, intrusive,
# không có script nào đăng nhập bằng mật khẩu đoán, gửi dữ liệu ra Internet.
SCRIPTS = (
    "ssl-cert",
    "sslv2",
    "ssl-poodle",
    "ssl-heartbleed",
    "smb-protocols",
    "smb-security-mode",
    "smb2-security-mode",
    "smb-vuln-ms17-010",
    "rdp-enum-encryption",
    "ssh2-enum-algos",
    "sshv1",
    "ftp-anon",
    "redis-info",
    "mongodb-info",
    "memcached-info",
    "docker-version",
    "rsync-list-modules",
    "vnc-info",
)
PORTS_FILE = "/etc/bo-quet/cong"
# Gõ cửa vài cổng hay mở. Máy trả lời, kể cả từ chối, là máy đang bật.
KNOCK = "22,23,80,135,139,443,445,554,3389,5000,8080,8291,8443,9100"
# --unprivileged: chỉ mở kết nối TCP như một phần mềm bình thường, không tự nặn gói tin.
# Tốc độ thấp để thiết bị yếu, đường VPN không bị nghẽn.
COMMON = ("nmap", "--unprivileged", "-n", "-T3", "--max-rate", "100", "-iL", "-", "-oX", "-")
FIND = (*COMMON, "-sn", f"-PS{KNOCK}", "--max-retries", "1")
LOOK = (
    *COMMON,
    *("-Pn", "-sT", "-sV", "--version-light", "--max-retries", "2", "--max-parallelism", "20"),
    *("--script", ",".join(SCRIPTS), "--script-timeout", "60s", "--host-timeout", "20m"),
)
# (câu lệnh, số IP nhiều nhất mỗi lượt, số giây lâu nhất)
KINDS = {"find": (FIND, 256, 15 * 60), "look": (LOOK, 4, 45 * 60)}
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
MOST_TEXT = 4000
DEEPEST = 8


def command(kind):
    line = list(KINDS[kind][0])
    return line + ["-p", Path(PORTS_FILE).read_text().strip()] if kind == "look" else line


def targets(kind, addresses):
    """Danh sách IP đã kiểm tra. Chỉ nhận từng IP nội bộ, không nhận dải, tên máy, tham số."""
    if not isinstance(addresses, list) or not 0 < len(addresses) <= KINDS[kind][1]:
        raise ValueError("số IP")
    for address in addresses:
        if not isinstance(address, str) or not re.fullmatch(r"[0-9.]{7,15}", address):
            raise ValueError("không phải IP")
        if not any(ipaddress.IPv4Address(address) in network for network in PRIVATE):
            raise ValueError("không phải IP nội bộ")
    return list(dict.fromkeys(addresses))


def _value(node, depth=0):
    """Phần có cấu trúc của script: table thành dict hoặc list, elem thành chữ."""
    if node.tag == "elem":
        return (node.text or "")[:MOST_TEXT]
    if depth > DEEPEST:
        return None
    rows = [child for child in node if child.tag in ("elem", "table")]
    if rows and all(child.get("key") for child in rows):
        return {child.get("key"): _value(child, depth + 1) for child in rows}
    return [_value(child, depth + 1) for child in rows]


def _scripts(node):
    found = {}
    for script in node.findall("script"):
        output = script.get("output", "")[:MOST_TEXT]
        found[script.get("id")] = {"text": output, "data": _value(script)}
    return found


def _port(node):
    service = node.find("service")
    service = service.attrib if service is not None else {}
    return {
        "port": int(node.get("portid")),
        # Đoán theo số cổng thì không tính là đã nhận ra dịch vụ.
        "service": service.get("name", "") if service.get("method") == "probed" else "",
        "guess": service.get("name", ""),
        "product": service.get("product", "")[:200],
        "version": service.get("version", "")[:100],
        "more": service.get("extrainfo", "")[:200],
        "is_tls": service.get("tunnel") == "ssl",
        "scripts": _scripts(node),
    }


def parse(text):
    """Kết quả dạng XML thành danh sách máy đang bật."""
    hosts = []
    for host in ET.fromstring(text).findall("host"):  # noqa: S314 (do nmap ở máy này viết ra)
        state = host.find("status")
        address = host.find("address[@addrtype='ipv4']")
        if address is None or state is None or state.get("state") != "up":
            continue
        ports = [
            _port(port)
            for port in host.iterfind("ports/port")
            if port.find("state").get("state") == "open"
        ]
        at_host = host.find("hostscript")
        hosts.append(
            {
                "ip": address.get("addr"),
                "ports": ports,
                "scripts": _scripts(at_host) if at_host is not None else {},
                "is_cut": host.get("timedout") == "true",
            }
        )
    return hosts
