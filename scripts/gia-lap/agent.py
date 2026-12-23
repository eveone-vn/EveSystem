"""Agent Windows giả lập, chỉ dùng khi kiểm thử. Dùng đúng chứng chỉ trong bộ cài.

Chạy: python agent.py <thư mục đã giải nén bộ cài> [cổng]
"""

import ssl
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STARTED = time.time()


def metrics():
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


class Agent(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(metrics().encode())


def main(folder, port=9182):
    folder = Path(folder)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(folder / "agent.crt", folder / "agent.key")
    context.load_verify_locations(folder / "ca.crt")
    context.verify_mode = ssl.CERT_REQUIRED
    server = ThreadingHTTPServer(("0.0.0.0", int(port)), Agent)  # noqa: S104 (mạng thử)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print("Agent giả lập đã chạy", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main(*sys.argv[1:])
