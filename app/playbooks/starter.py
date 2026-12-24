"""Kịch bản có sẵn. Vào thư viện ở trạng thái chờ duyệt, Super Admin đọc rồi duyệt mới chạy được.

Mẫu trả lời của FortiGate, Cisco, Ruijie, Aruba CX lấy theo tài liệu hãng, chưa đối chiếu với
thiết bị thật. Phần thay đổi của các hãng này còn khoá tới khi có hồ sơ thử.
"""

from django.db import transaction

from . import content as contents
from .content import HAS, HAS_NOT, OK
from .models import Playbook
from .rules import Platform

MT, FG, LX = Platform.MIKROTIK, Platform.FORTIGATE, Platform.LINUX
CS, RJ, CX, AS = Platform.CISCO, Platform.RUIJIE, Platform.ARUBA_CX, Platform.ARUBA_S
WD, AD = Platform.WINDOWS, Platform.AD
# Lệnh lưu cấu hình của các switch gõ theo kiểu Cisco.
SAVE = {CS: "write memory", RJ: "write", CX: "write memory"}
# Lệnh của MikroTik trả về số mục tìm thấy, 0 hoặc 1.
FOUND, NOT_FOUND = (HAS, "1"), (HAS, "0")


def _ask(key, label, kind, choices=()):
    return {"key": key, "label": label, "type": kind, "choices": list(choices)}


def _read(platform, title, command, expect=OK, value=""):
    return _step(platform, title, command, expect, value)


def _step(platform, title, command, expect=OK, value="", undo="", no_undo=""):
    return {
        "platform": str(platform),
        "title": title,
        "command": command,
        "expect": expect,
        "value": value,
        "undo": undo,
        "no_undo": no_undo,
    }


def _reads(platform, *rows):
    return [_read(platform, *row) for row in rows]


def _port(platform, *lines):
    """Vào đúng một cổng của switch, làm, thoát ra, lưu cấu hình."""
    middle = "\n".join(lines)
    return f"configure terminal\ninterface {{cong}}\n{middle}\nend\n{SAVE[platform]}"


def _forti_port(line):
    return f'config system interface\nedit "{{cong}}"\n{line}\nnext\nend'


HEALTH = {
    "name": "Kiểm tra sức khoẻ thiết bị",
    "summary": "CPU, bộ nhớ, ổ đĩa, cổng, lỗi gần đây. Chỉ đọc, đặt lịch chạy mỗi sáng được.",
    "inputs": [],
    "steps": [
        *_reads(
            MT,
            ("CPU, bộ nhớ, thời gian chạy", "/system resource print"),
            ("Nhiệt độ, nguồn", "/system health print"),
            ("Lưu lượng, lỗi từng cổng", "/interface print stats"),
            ("Lỗi trong nhật ký", '/log print where topics~"error"'),
        ),
        *_reads(
            FG,
            ("Phiên bản, bản quyền", "get system status"),
            ("CPU, bộ nhớ, số phiên", "get system performance status"),
            ("Trạng thái cổng", "get system interface physical"),
            ("Trạng thái HA", "get system ha status"),
        ),
        *_reads(
            LX,
            ("Tải, thời gian chạy", "uptime"),
            ("Bộ nhớ", "free -m"),
            ("Ổ đĩa", "df -h"),
            ("Tiến trình dùng nhiều CPU", "ps -eo pid,user,pcpu,pmem,comm --sort=-pcpu"),
            ("Dịch vụ đang lỗi", "systemctl list-units --failed --no-pager", HAS, "0 loaded units"),
        ),
        *_reads(
            CS,
            ("Phiên bản, thời gian chạy", "show version"),
            ("CPU", "show processes cpu"),
            ("Bộ nhớ", "show memory statistics"),
            ("Quạt, nguồn, nhiệt độ", "show environment all"),
            ("Lỗi trên cổng", "show interfaces counters errors"),
        ),
        *_reads(
            RJ,
            ("Phiên bản, thời gian chạy", "show version"),
            ("CPU", "show cpu"),
            ("Bộ nhớ", "show memory"),
            ("Quạt, nguồn, nhiệt độ", "show environment"),
            ("Lỗi trên cổng", "show interfaces counters errors"),
        ),
        *_reads(
            CX,
            ("CPU, bộ nhớ, thời gian chạy", "show system"),
            ("Quạt, nguồn, nhiệt độ", "show environment"),
            ("Trạng thái cổng", "show interface brief"),
            ("Sự kiện gần đây", "show events -r"),
        ),
        *_reads(
            AS,
            ("CPU, bộ nhớ, thời gian chạy", "show system"),
            ("Trạng thái cổng", "show interfaces brief"),
            ("Nhật ký gần đây", "show logging -r"),
        ),
        *_reads(
            WD,
            ("Thời gian chạy", "Get-Uptime"),
            ("Ổ đĩa logic", "Get-Volume"),
            ("Ổ đĩa vật lý", "Get-PhysicalDisk"),
            ("Lỗi hệ thống gần đây", "Get-WinEvent -LogName System -MaxEvents 20"),
        ),
    ],
}

LOST = "100% packet loss"
NO_REPLY = "Success rate is 0 percent"
DIAGNOSE = {
    "name": "Chẩn đoán mất mạng",
    "summary": "Từ thiết bị thử tới một IP, xem đường đi, bảng định tuyến, ARP, cổng. Chỉ đọc.",
    "inputs": [_ask("ip", "IP không tới được", "ip")],
    "steps": [
        *_reads(
            MT,
            ("Ping", "/ping {ip} count=5", HAS_NOT, "packet-loss=100%"),
            ("Đường đi", "/tool traceroute {ip} count=1"),
            ("Bảng định tuyến", "/ip route print"),
            ("ARP của IP này", "/ip arp print where address={ip}"),
            ("Trạng thái cổng", "/interface print"),
        ),
        *_reads(
            FG,
            ("Ping", "execute ping {ip}", HAS_NOT, LOST),
            ("Đường đi", "execute traceroute {ip}"),
            ("Tuyến tới IP này", "get router info routing-table details {ip}"),
            ("Bảng ARP", "get system arp"),
            ("Trạng thái cổng", "get system interface physical"),
            ("Đường hầm IPsec", "get vpn ipsec tunnel summary"),
        ),
        *_reads(
            LX,
            ("Ping", "ping -c 5 {ip}"),
            ("Đường đi", "traceroute -n {ip}"),
            ("Bảng định tuyến", "ip route"),
            ("Bảng ARP", "ip neigh"),
            ("Địa chỉ IP", "ip addr"),
        ),
        *_reads(
            CS,
            ("Ping", "ping {ip}", HAS_NOT, NO_REPLY),
            ("Trạng thái cổng", "show interfaces status"),
            ("Bảng định tuyến", "show ip route"),
            ("Bảng ARP", "show ip arp"),
            ("Bảng MAC", "show mac address-table"),
        ),
        *_reads(
            RJ,
            ("Ping", "ping {ip}", HAS_NOT, NO_REPLY),
            ("Trạng thái cổng", "show interfaces status"),
            ("Bảng định tuyến", "show ip route"),
            ("Bảng ARP", "show arp"),
            ("Bảng MAC", "show mac-address-table"),
        ),
        *_reads(
            CX,
            ("Ping", "ping {ip}", HAS_NOT, LOST),
            ("Trạng thái cổng", "show interface brief"),
            ("Bảng định tuyến", "show ip route"),
            ("Bảng ARP", "show arp"),
            ("Bảng MAC", "show mac-address-table"),
        ),
        *_reads(
            AS,
            ("Ping", "ping {ip}"),
            ("Trạng thái cổng", "show interfaces brief"),
            ("Bảng định tuyến", "show ip route"),
            ("Bảng ARP", "show arp"),
            ("Bảng MAC", "show mac-address"),
        ),
        *_reads(
            WD,
            ("Thử kết nối", "Test-NetConnection {ip}"),
            ("Cấu hình IP", "Get-NetIPConfiguration"),
            ("Bảng định tuyến", "Get-NetRoute"),
            ("Card mạng", "Get-NetAdapter"),
        ),
    ],
}

# Phải có nháy: thiếu nháy thì RouterOS 7 coi EVE-Chan là phép trừ, không tìm ra luật nào.
DROPS = '/ip firewall filter print count-only where src-address-list="EVE-Chan" action=drop'
COUNT = "/ip firewall address-list print count-only where list=EVE-Chan address={ip}"
BLOCK_IP = {
    "name": "Chặn một IP",
    "summary": "Thêm IP vào nhóm EVE-Chan. Tường lửa phải có sẵn một luật chặn dùng nhóm này. "
    "Kết nối đang mở của IP đó chưa bị cắt ngay.",
    "inputs": [
        _ask("ip", "IP cần chặn", "public-ip"),
        _ask("ly_do", "Lý do, không dấu", "note"),
    ],
    "steps": [
        _read(MT, "Đã có luật chặn dùng nhóm EVE-Chan", DROPS, HAS_NOT, "0"),
        _read(MT, "Luật chặn đó đang bật", f"{DROPS} disabled=yes", *NOT_FOUND),
        _read(MT, "IP này chưa nằm trong nhóm", COUNT, *NOT_FOUND),
        _step(
            MT,
            "Thêm IP vào nhóm chặn",
            '/ip firewall address-list add list=EVE-Chan address={ip} comment="{ly_do}"',
            undo="/ip firewall address-list remove [find list=EVE-Chan address={ip}]",
        ),
        _read(MT, "IP đã nằm trong nhóm", COUNT, *FOUND),
        _read(
            FG,
            "Đã có nhóm EVE-Chan",
            'get firewall addrgrp "EVE-Chan"',
            HAS,
            "member",
        ),
        _step(
            FG,
            "Tạo địa chỉ cần chặn",
            'config firewall address\nedit "EVE-{ip}"\nset subnet {ip} 255.255.255.255\n'
            'set comment "{ly_do}"\nnext\nend',
            undo='config firewall address\ndelete "EVE-{ip}"\nend',
        ),
        _step(
            FG,
            "Thêm vào nhóm chặn",
            'config firewall addrgrp\nedit "EVE-Chan"\nappend member "EVE-{ip}"\nnext\nend',
            undo='config firewall addrgrp\nedit "EVE-Chan"\nunselect member "EVE-{ip}"\nnext\nend',
        ),
        _read(
            FG,
            "Địa chỉ đã nằm trong nhóm",
            'get firewall addrgrp "EVE-Chan"',
            HAS,
            "EVE-{ip}",
        ),
    ],
}

PORT = _ask("cong", "Tên cổng, đúng như thiết bị hiện", "port")


def _switch(turns_on):
    """Bật hoặc tắt cổng. Bước đầu chắc chắn cổng đang ở trạng thái ngược lại, để hoàn tác đúng."""
    do, back = ("no shutdown", "shutdown") if turns_on else ("shutdown", "no shutdown")
    word, other = ("enable", "disable") if turns_on else ("disable", "enable")
    way, way_back = ("up", "down") if turns_on else ("down", "up")
    now, then = ("tắt", "Bật") if turns_on else ("bật", "Tắt")
    count = "/interface print count-only where name={cong} disabled="
    is_off = {True: "yes", False: "no"}
    first, action = f"Cổng đang {now}", f"{then} cổng"
    steps = [
        _read(MT, first, count + is_off[turns_on], *FOUND),
        _step(MT, action, f"/interface {word} {{cong}}", undo=f"/interface {other} {{cong}}"),
        _read(MT, "Thiết bị đã nhận", count + is_off[not turns_on], *FOUND),
        _step(
            FG,
            action,
            _forti_port(f"set status {way}"),
            undo=_forti_port(f"set status {way_back}"),
        ),
    ]
    for platform, command, said in (
        (CS, "show interfaces {cong}", "administratively down"),
        (RJ, "show interfaces {cong}", "administratively down"),
        (CX, "show interface {cong}", "administratively down"),
    ):
        steps += [
            _read(platform, first, command, HAS if turns_on else HAS_NOT, said),
            _step(platform, action, _port(platform, do), undo=_port(platform, back)),
            _read(platform, "Thiết bị đã nhận", command, HAS_NOT if turns_on else HAS, said),
        ]
    return steps


PORT_OFF = {
    "name": "Tắt một cổng",
    "summary": "Cắt một máy khỏi mạng. Cổng đang nối tới switch, router, tường lửa thì bị từ chối.",
    "inputs": [PORT],
    "steps": _switch(turns_on=False),
}
PORT_ON = {
    "name": "Bật một cổng",
    "summary": "Bật lại cổng đang tắt bằng cấu hình.",
    "inputs": [PORT],
    "steps": _switch(turns_on=True),
}

COMMENT = '/interface print count-only where name={{cong}} comment="{}"'.format
SET_COMMENT = '/interface set {{cong}} comment="{}"'.format
NEW_NOTE = _ask("mo_ta", "Mô tả mới, không dấu", "note")
NOTE_CHANGE = {
    "name": "Đổi mô tả cổng",
    "summary": "Cho cổng đã có mô tả. Mô tả đang có dùng để hoàn tác, ghi sai thì không chạy.",
    "inputs": [PORT, _ask("mo_ta_cu", "Mô tả đang có, đúng từng chữ", "note"), NEW_NOTE],
    "steps": [
        _read(MT, "Mô tả đang có đúng như đã ghi", COMMENT("{mo_ta_cu}"), *FOUND),
        _step(MT, "Đổi mô tả", SET_COMMENT("{mo_ta}"), undo=SET_COMMENT("{mo_ta_cu}")),
        _read(MT, "Thiết bị đã nhận", COMMENT("{mo_ta}"), *FOUND),
        _step(
            FG,
            "Đổi mô tả",
            _forti_port('set description "{mo_ta}"'),
            undo=_forti_port('set description "{mo_ta_cu}"'),
        ),
        *(
            step
            for platform, command in (
                (CS, "show interfaces {cong}"),
                (RJ, "show interfaces {cong}"),
                (CX, "show interface {cong}"),
            )
            for step in (
                _read(platform, "Mô tả đang có đúng như đã ghi", command, HAS, "{mo_ta_cu}"),
                _step(
                    platform,
                    "Đổi mô tả",
                    _port(platform, "description {mo_ta}"),
                    undo=_port(platform, "description {mo_ta_cu}"),
                ),
                _read(platform, "Thiết bị đã nhận", command, HAS, "{mo_ta}"),
            )
        ),
    ],
}
NOTE_NEW = {
    "name": "Đặt mô tả cho cổng chưa có",
    "summary": "Cho cổng chưa có mô tả. Hoàn tác là xoá mô tả vừa đặt.",
    "inputs": [PORT, NEW_NOTE],
    "steps": [
        _read(
            MT,
            "Cổng chưa có mô tả",
            "/interface print terse where name={cong}",
            HAS_NOT,
            "comment=",
        ),
        _step(MT, "Đặt mô tả", SET_COMMENT("{mo_ta}"), undo=SET_COMMENT("")),
        _read(MT, "Thiết bị đã nhận", COMMENT("{mo_ta}"), *FOUND),
        *(
            step
            for platform, command in (
                (CS, "show interfaces {cong}"),
                (RJ, "show interfaces {cong}"),
                (CX, "show interface {cong}"),
            )
            for step in (
                _read(platform, "Cổng chưa có mô tả", command, HAS_NOT, "Description: "),
                _step(
                    platform,
                    "Đặt mô tả",
                    _port(platform, "description {mo_ta}"),
                    undo=_port(platform, "no description"),
                ),
                _read(platform, "Thiết bị đã nhận", command, HAS, "{mo_ta}"),
            )
        ),
    ],
}

RESTART = {
    "name": "Khởi động lại dịch vụ Linux",
    "summary": "Khởi động lại một dịch vụ, xem lại trạng thái, nhật ký. Dịch vụ ngừng vài giây.",
    "inputs": [_ask("dich_vu", "Tên dịch vụ, ví dụ nginx", "service")],
    "steps": [
        _read(LX, "Dịch vụ đang chạy", "systemctl is-active {dich_vu}"),
        _step(
            LX,
            "Khởi động lại",
            "sudo -n systemctl restart {dich_vu}",
            no_undo="Khởi động lại không đổi cấu hình nên không có gì để trả về",
        ),
        _read(LX, "Dịch vụ chạy lại", "systemctl is-active {dich_vu}"),
        _read(LX, "Trạng thái chi tiết", "systemctl status {dich_vu} --no-pager"),
    ],
}


def _vlan(platform, before, after, set_to):
    return [
        *(_read(platform, *row) for row in before),
        _step(
            platform,
            "Gán VLAN mới",
            _port(platform, set_to.format("{vlan}")),
            undo=_port(platform, set_to.format("{vlan_cu}")),
        ),
        _read(platform, "Thiết bị đã nhận", *after),
    ]


ASK_PORT = "show interfaces {cong} switchport"
VLAN = {
    "name": "Gán VLAN cho cổng",
    "summary": "Chỉ dùng cho cổng access. Cổng trunk, cổng nối tới switch, router bị từ chối.",
    "inputs": [
        PORT,
        _ask("vlan_cu", "VLAN đang dùng", "vlan"),
        _ask("vlan", "VLAN mới", "vlan"),
    ],
    "steps": [
        *_vlan(
            CS,
            [
                ("Đã có VLAN mới trên switch", "show vlan id {vlan}", HAS_NOT, "not found"),
                ("Cổng là access", ASK_PORT, HAS, "Administrative Mode: static access"),
                ("Đúng VLAN đang dùng", ASK_PORT, HAS, "Access Mode VLAN: {vlan_cu}"),
            ],
            (ASK_PORT, HAS, "Access Mode VLAN: {vlan}"),
            "switchport access vlan {}",
        ),
        *_vlan(
            RJ,
            [
                ("Cổng không phải trunk", ASK_PORT, HAS_NOT, "trunk"),
                ("Cổng không phải hybrid", ASK_PORT, HAS_NOT, "hybrid"),
                ("Đúng VLAN đang dùng", ASK_PORT, HAS, "{vlan_cu}"),
            ],
            (ASK_PORT, HAS, "{vlan}"),
            "switchport access vlan {}",
        ),
        *_vlan(
            CX,
            [
                ("Đã có VLAN mới trên switch", "show vlan {vlan}"),
                ("Cổng là access", "show interface {cong}", HAS, "VLAN Mode: access"),
                ("Đúng VLAN đang dùng", "show interface {cong}", HAS, "Access VLAN: {vlan_cu}"),
            ],
            ("show interface {cong}", HAS, "Access VLAN: {vlan}"),
            "vlan access {}",
        ),
    ],
}

ACCOUNT = "Get-ADUser -Identity {ten} -Properties LockedOut,Enabled,LastLogonDate"
UNLOCK = {
    "name": "Mở khoá tài khoản AD",
    "summary": "Mở khoá người dùng nhập sai mật khẩu nhiều lần. Tài khoản quản trị bị từ chối. "
    "Mật khẩu tài khoản mở khoá phải nhập mỗi lần chạy.",
    "inputs": [_ask("ten", "Tên đăng nhập, ví dụ nguyen.van.a", "account")],
    "steps": [
        _read(
            AD,
            "Không phải tài khoản quản trị",
            "Get-ADUser -Identity {ten} -Properties adminCount",
            HAS_NOT,
            "adminCount : 1",
        ),
        _read(AD, "Tài khoản đang bị khoá", ACCOUNT, HAS, "LockedOut : True"),
        _step(
            AD,
            "Mở khoá",
            "Unlock-EveADUser -Identity {ten}",
            no_undo="AD không có lệnh khoá lại. Muốn chặn người này thì Disable Account trên DC",
        ),
        _read(AD, "Đã hết khoá", ACCOUNT, HAS, "LockedOut : False"),
    ],
}

# Mã giữ nguyên qua các phiên bản, EveSystem nhờ mã để biết kịch bản nào là của mình.
STARTERS = {
    "suc-khoe": HEALTH,
    "mat-mang": DIAGNOSE,
    "chan-ip": BLOCK_IP,
    "tat-cong": PORT_OFF,
    "bat-cong": PORT_ON,
    "doi-mo-ta": NOTE_CHANGE,
    "dat-mo-ta": NOTE_NEW,
    "dich-vu": RESTART,
    "gan-vlan": VLAN,
    "mo-khoa-ad": UNLOCK,
}


@transaction.atomic
def install():
    """Thêm kịch bản còn thiếu, đưa bản mới của EveSystem vào những kịch bản chưa ai sửa.

    Bản mới luôn chờ duyệt lại. Kịch bản đã có người sửa thì giữ nguyên bản của người đó.
    """
    added = []
    for code, content in STARTERS.items():
        level = contents.check(content)
        playbook = Playbook.objects.select_for_update().filter(starter=code).first()
        if playbook is None:
            name = content["name"]
            if Playbook.objects.filter(name__iexact=name).exists():
                content = content | {"name": f"{name} (có sẵn)"}
            playbook = Playbook(name=content["name"], starter=code)
        elif playbook.latest.author_id or playbook.latest.content["steps"] == content["steps"]:
            continue
        playbook.save_version(content, level, None)
        added.append(playbook)
    return added
