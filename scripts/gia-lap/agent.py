"""Agent Windows, Linux giả lập, chỉ dùng khi kiểm thử. Dùng đúng chứng chỉ trong bộ cài.

Chạy: python agent.py <thư mục đã giải nén bộ cài> [windows | linux]
"""

import ssl
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STARTED = time.time()


def windows():
    ran = time.time() - STARTED
    gb = 1024**3
    lines = []
    for core in ("0,0", "0,1"):
        lines += [
            f'windows_cpu_time_seconds_total{{core="{core}",mode="idle"}} {5000 + ran * 0.7}',
            f'windows_cpu_time_seconds_total{{core="{core}",mode="user"}} {900 + ran * 0.3}',
        ]
    lines += [
        f"windows_memory_available_bytes {6 * gb}",
        f"windows_memory_physical_free_bytes {5 * gb}",
        f"windows_memory_physical_total_bytes {16 * gb}",
        f'windows_logical_disk_size_bytes{{volume="C:"}} {100 * gb}',
        f'windows_logical_disk_free_bytes{{volume="C:"}} {45 * gb}',
        f'windows_logical_disk_size_bytes{{volume="D:"}} {500 * gb}',
        f'windows_logical_disk_free_bytes{{volume="D:"}} {60 * gb}',
        f'windows_logical_disk_size_bytes{{volume="HarddiskVolume1"}} {gb // 2}',
        f'windows_logical_disk_free_bytes{{volume="HarddiskVolume1"}} {gb // 4}',
        f'windows_net_bytes_received_total{{nic="Ethernet0"}} {1e9 + ran * 250_000}',
        f'windows_net_bytes_sent_total{{nic="Ethernet0"}} {2e9 + ran * 125_000}',
        'windows_net_current_bandwidth_bytes{nic="Ethernet0"} 1.25e+08',
        'windows_net_packets_received_errors_total{nic="Ethernet0"} 0',
        'windows_net_packets_outbound_errors_total{nic="Ethernet0"} 0',
        f"windows_system_boot_time_timestamp {STARTED - 86400 * 12}",
        'windows_os_info{product="Windows Server 2022 Standard",version="10.0.20348"} 1',
        # Domain Controller, DHCP Server: một scope gần đầy, một scope đang tắt.
        'windows_dhcp_scope_info{scope="10.20.0.0",scope_name="Van phong"} 1',
        'windows_dhcp_scope_addresses_in_use{scope="10.20.0.0"} 180',
        'windows_dhcp_scope_addresses_free{scope="10.20.0.0"} 20',
        'windows_dhcp_scope_state{scope="10.20.0.0",state="Enabled"} 1',
        'windows_dhcp_scope_info{scope="10.21.0.0",scope_name="Cu"} 1',
        'windows_dhcp_scope_addresses_in_use{scope="10.21.0.0"} 200',
        'windows_dhcp_scope_addresses_free{scope="10.21.0.0"} 0',
        'windows_dhcp_scope_state{scope="10.21.0.0",state="Disabled"} 1',
        'eve_ad_locked_accounts{domain="gia-lap.lan"} 6',
        f"eve_ad_checked_timestamp_seconds {int(time.time())}",
        'eve_ad_replication_failures{partner="DC02"} 4',
        f'eve_ad_replication_last_success_timestamp_seconds{{partner="DC02"}} {int(STARTED) - 7200}',
    ]
    for name, mode, state in (
        ("Netlogon", "auto", "running"),
        ("Spooler", "auto", "stopped"),
        ("sppsvc", "auto", "stopped"),
        ("Themes", "manual", "stopped"),
    ):
        for item in ("auto", "boot", "disabled", "manual", "system"):
            value = int(item == mode)
            lines.append(
                f'windows_service_start_mode{{service="{name}",start_mode="{item}"}} {value}'
            )
        for item in ("running", "stopped", "paused"):
            value = int(item == state)
            lines.append(f'windows_service_state{{service="{name}",state="{item}"}} {value}')
    return "\n".join(lines) + "\n"


def linux():
    ran = time.time() - STARTED
    gb = 1024**3
    lines = [
        f"node_memory_MemTotal_bytes {8 * gb}",
        f"node_memory_MemAvailable_bytes {2 * gb}",
        f"node_boot_time_seconds {STARTED - 86400 * 3}",
        'node_os_info{id="ubuntu",pretty_name="Ubuntu 24.04.5 LTS",version_id="24.04"} 1',
        f'node_network_receive_bytes_total{{device="ens33"}} {1e9 + ran * 500_000}',
        f'node_network_transmit_bytes_total{{device="ens33"}} {1e9 + ran * 125_000}',
        'node_network_receive_errs_total{device="ens33"} 0',
        'node_network_transmit_errs_total{device="ens33"} 0',
        'node_network_up{device="ens33"} 1',
        'node_network_speed_bytes{device="ens33"} 1.25e+08',
    ]
    for core in (0, 1):
        for mode, start, part in (("idle", 5000, 0.5), ("iowait", 100, 0.1), ("user", 900, 0.4)):
            total = start + ran * part
            lines.append(f'node_cpu_seconds_total{{cpu="{core}",mode="{mode}"}} {total}')
    # Tổng, còn trống, còn dùng được: 5 GB dành riêng cho root không tính là còn trống.
    for disk, point, kind, size, free, avail in (
        ("/dev/sda2", "/", "ext4", 105, 25, 20),
        ("/dev/sdb1", "/du-lieu", "xfs", 200, 190, 190),
        ("tmpfs", "/run", "tmpfs", 1, 1, 1),
    ):
        labels = f'device="{disk}",fstype="{kind}",mountpoint="{point}"'
        for name, value in (("size", size), ("free", free), ("avail", avail)):
            lines.append(f"node_filesystem_{name}_bytes{{{labels}}} {value * gb}")
    return "\n".join(lines) + "\n"


SYSTEMS = {"windows": (9182, windows), "linux": (9100, linux)}


class Agent(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(self.server.metrics().encode())


def main(folder, system="windows"):
    folder = Path(folder)
    port, metrics = SYSTEMS[system]
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(folder / "agent.crt", folder / "agent.key")
    context.load_verify_locations(folder / "ca.crt")
    context.verify_mode = ssl.CERT_REQUIRED
    server = ThreadingHTTPServer(("0.0.0.0", port), Agent)  # noqa: S104 (mạng thử)
    server.metrics = metrics
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print("Agent giả lập đã chạy", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main(*sys.argv[1:])
