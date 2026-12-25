"""So số liệu trong Prometheus với dữ liệu giả lập. Chạy bằng manage.py shell, in ra chỗ sai."""

import time

from diagram import lldp
from inventory.models import Device
from monitor.models import Monitor
from monitor.prometheus import query

WANTED = {
    "mikrotik": {
        "eve:cpu:percent": 11,
        "eve:ram:percent": 25,
        'eve:disk:percent{disk="system disk"}': 37.5,
        'eve:temperature:celsius{name="cpu-temperature"}': 52,
        "eve:dhcp:leases": 140,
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
        'eve:dhcp:percent{scope="1.1"}': 88,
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
        "eve:ups:on_battery": 0,
        "eve:ups:minutes_left": 40,
        "eve:ups:load_percent": 18,
        "eve:ups:battery_percent": 96,
        'eve:hardware:state{part="ups-battery"}': 1,
    },
    "ups": {
        "eve:ups:on_battery": 1,
        "eve:ups:minutes_left": 36,
        "eve:ups:load_percent": 41,
        "eve:ups:battery_percent": 72,
        'eve:ups:info{model="Smart-UPS 3000"}': 1,
        'eve:hardware:state{part="ups-battery"}': 1,
        'eve:temperature:celsius{name="Pin UPS"}': 31,
    },
    "windows": {
        "eve:cpu:percent": 20,
        "eve:ram:percent": 65,
        'eve:disk:percent{disk="C:"}': 60,
        "count(eve:disk:percent)": 1,
        "eve:uptime:seconds": 1209600,
    },
    "windows-agent": {
        "round(eve:cpu:percent)": 30,
        "eve:ram:percent": 62.5,
        'eve:disk:percent{disk="D:"}': 88,
        "count(eve:disk:percent)": 2,
        "count(eve:service:stopped)": 1,
        'round(eve:port:in_bps{port="Ethernet0"}, 1e5)': 2e6,
        'eve:dhcp:percent{scope="10.20.0.0"}': 90,
        "count(eve:dhcp:percent)": 1,
        'eve:dhcp:info{name="Van phong"}': 1,
        'eve:ad:locked{domain="gia-lap.lan"}': 6,
        'eve:ad:replication_failures{partner="DC02"}': 4,
    },
    "linux-agent": {
        "round(eve:cpu:percent)": 40,
        "eve:ram:percent": 75,
        'eve:disk:percent{disk="/"}': 80,
        "count(eve:disk:percent)": 2,
        "round(eve:uptime:seconds, 3600)": 259200,
        'eve:port:speed_bps{port="ens33"}': 1e9,
        'round(eve:port:in_bps{port="ens33"}, 1e5)': 4e6,
        'eve:version:info{version="Ubuntu 24.04.5 LTS"}': 1,
    },
    "cisco": {
        "eve:cpu:percent": 23,
        "eve:ram:percent": 75,
        'eve:temperature:celsius{name="SW#1, Sensor#1"}': 44,
        'eve:hardware:state{part="power",name="Sw1, PS1"}': 0,
        'eve:hardware:state{part="power",name="Sw1, PS2"}': 2,
        'count(eve:hardware:state{part="fan"})': 1,
        'eve:port:up{port="Gi1/0/2"}': 0,
        'round(eve:port:in_bps{port="Gi1/0/1"}, 1e5)': 1e6,
    },
    "cisco-sb": {
        "eve:cpu:percent": 17,
        'eve:hardware:state{part="fan",name="fan1_unit1"}': 1,
    },
    "ruijie": {
        "eve:cpu:percent": 12,
        "eve:ram:percent": 46,
        'eve:temperature:celsius{name="CPU"}': 51,
        'eve:hardware:state{part="power",name="2"}': 1,
        'eve:hardware:state{part="fan",name="1/2"}': 2,
        'count(eve:hardware:state{part="fan"})': 2,
    },
    "unifi": {
        "eve:clients:count": 28,
        "eve:uptime:seconds": 432000,
        'eve:version:info{version="6.6.77.15402"}': 1,
    },
    "aruba-ap": {
        "eve:cpu:percent": 14,
        "eve:ram:percent": 40,
        "eve:clients:count": 21,
        'eve:hardware:state{part="ap",name="AP-TANG1"}': 0,
        'eve:hardware:state{part="ap",name="AP-TANG2"}': 1,
    },
    "aruba-s": {
        "eve:cpu:percent": 9,
        "eve:ram:percent": 30,
        'eve:hardware:state{part="sensor",name="Fan Sensor"}': 2,
        'count(eve:hardware:state{part="sensor"})': 2,
    },
    "aruba-cx": {
        "eve:cpu:percent": 21,
        "eve:ram:percent": 33,
        'eve:temperature:celsius{name="1/1-CPU"}': 48.5,
        'eve:hardware:state{part="power",name="1/2"}': 2,
        'eve:hardware:state{part="fan",name="1/1/1"}': 0,
    },
    "idrac": {
        "eve:uptime:seconds": 864000,
        'eve:temperature:celsius{name="System Board Inlet Temp"}': 25,
        'eve:hardware:state{part="disk",name="Disk 1 in Backplane 1 of RAID Controller in SL 3"}': 0,
        'eve:hardware:state{part="disk",name="Disk 2 in Backplane 1 of RAID Controller in SL 3"}': 2,
        'eve:hardware:state{part="disk-health",name=~"Disk 3.*"}': 1,
        'eve:hardware:state{part="raid"}': 2,
        'eve:hardware:state{part="battery"}': 0,
        'eve:hardware:state{part="memory"}': 0,
        'eve:hardware:state{part="power",name="PS2 Status"}': 2,
        'eve:hardware:state{part="fan",name="System Board Fan2A"}': 1,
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


def neighbours():
    """Đọc LLDP thật qua snmp_exporter."""
    rows, problem = lldp.ask(Monitor.objects.get(device__name="GIA-cisco"))
    found = {(row.port, row.name, row.other_port, row.address) for row in rows}
    wanted = {
        ("Gi1/0/1", "GIA-mikrotik.noi-bo.lan", "ether2", "10.10.0.1"),
        ("Gi1/0/2", "IP-PHONE-01", "SW port", None),
    }
    return [] if found == wanted else [f"LLDP: cần {wanted}, đang là {found} {problem}"]


# Prometheus đọc xong mới đổi về tên chung, lần đầu phải chờ.
for _ in range(20):
    wrong = compare()
    if not wrong:
        break
    time.sleep(3)
wrong += neighbours()
print("\n".join(wrong) or "KHOP")
