"""So số liệu trong Prometheus với dữ liệu giả lập. Chạy bằng manage.py shell, in ra chỗ sai."""

import time

from inventory.models import Device
from monitor.prometheus import query

WANTED = {
    "mikrotik": {
        "eve:cpu:percent": 11,
        "eve:ram:percent": 25,
        'eve:disk:percent{disk="system disk"}': 37.5,
        'eve:temperature:celsius{name="cpu-temperature"}': 52,
        'eve:hardware:state{part="power",name="psu1"}': 0,
        'eve:hardware:state{part="power",name="psu2"}': 1,
        'eve:port:up{port="ether2"}': 1,
        'eve:port:up{port="ether3"}': 0,
        'eve:port:speed_bps{port="ether1"}': 1e9,
        'round(eve:port:in_bps{port="ether1"}, 1e5)': 1e6,
    },
    "fortigate": {
        "eve:cpu:percent": 37,
        "eve:ram:percent": 61,
        "eve:sessions:count": 15420,
        "eve:uptime:seconds": 2592000,
        'eve:vpn:up{name="VPN-BINHDUONG / LAN-BD"}': 1,
        'eve:vpn:up{name="VPN-DANANG / LAN-DN"}': 0,
        'eve:hardware:state{part="ha",name="FW-B"}': 1,
        'eve:temperature:celsius{name="CPU ON-DIE Temperature"}': 56.264,
    },
    "esxi": {
        "eve:cpu:percent": 58.5,
        "eve:ram:percent": 75,
        'eve:disk:percent{disk="5c18205f-7fb22b14-d42f-3cfdfebcea3c"}': 82,
        'eve:disk:percent{disk="NFS-ISO"}': 20,
        "count(eve:disk:percent)": 2,
    },
    "synology": {
        "eve:cpu:percent": 8,
        "eve:ram:percent": 25,
        'eve:disk:percent{disk="Volume 1"}': 87.5,
        "count(eve:disk:percent)": 1,
        'eve:hardware:state{part="raid",name="Volume 1"}': 2,
        'eve:hardware:state{part="disk",name="Disk 1"}': 0,
        'eve:hardware:state{part="disk",name="Disk 2"}': 2,
        'eve:hardware:state{part="disk-health",name="Disk 3"}': 1,
    },
    "windows": {
        "eve:cpu:percent": 20,
        "eve:ram:percent": 65,
        'eve:disk:percent{disk="C:"}': 60,
        "count(eve:disk:percent)": 1,
        "eve:uptime:seconds": 1209600,
    },
    "agent": {
        "round(eve:cpu:percent)": 30,
        "eve:ram:percent": 62.5,
        'eve:disk:percent{disk="D:"}': 88,
        "count(eve:disk:percent)": 2,
        "count(eve:service:stopped)": 1,
        'round(eve:port:in_bps{port="Ethernet0"}, 1e5)': 2e6,
    },
}


def compare():
    wrong = []
    for name, checks in WANTED.items():
        device = Device.objects.get(name=f"GIA-{name}").pk
        for expression, wanted in checks.items():
            # Thêm nhãn device vào đúng tên số liệu nằm trong biểu thức.
            start = expression.index("eve:")
            end = next(
                (i for i in range(start, len(expression)) if expression[i] in "{(),"),
                len(expression),
            )
            tail = expression[end:]
            labels = f'{{device="{device}"' + (
                "," + tail[1:] if tail.startswith("{") else "}" + tail
            )
            found = [s.value for s in query(expression[:end] + labels)]
            if len(found) != 1 or abs(found[0] - wanted) > 0.01 * max(wanted, 1):
                wrong.append(f"{name} {expression}: cần {wanted}, đang là {found}")
    return wrong


# Prometheus đọc xong mới đổi về tên chung, lần đầu phải chờ.
for _ in range(20):
    wrong = compare()
    if not wrong:
        break
    time.sleep(3)
print("\n".join(wrong) or "KHOP")
