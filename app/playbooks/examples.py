"""Lệnh mẫu hiện ở màn hình soạn. Bài thử bảo đảm mọi mẫu ở đây đều qua được bộ phân mức."""

from .rules import Platform

EXAMPLES = {
    Platform.MIKROTIK: [
        "/system resource print",
        "/interface print stats",
        "/interface ethernet monitor ether1 once",
        '/log print where topics="error"',
        "/ping 192.0.2.10 count=5",
        '/ip firewall address-list add list=EVE-Chan address=192.0.2.10 comment="ghi chu"',
        "/ip firewall address-list remove [find list=EVE-Chan address=192.0.2.10]",
        "/interface disable ether5",
        '/interface set ether5 comment="ghi chu"',
    ],
    Platform.FORTIGATE: [
        "get system status",
        "get system performance status",
        "get vpn ipsec tunnel summary",
        "execute ping 192.0.2.10",
        'config firewall addrgrp\nedit "EVE-Chan"\nappend member "EVE-may-la"\nnext\nend',
        'config system interface\nedit "port5"\nset status down\nnext\nend',
    ],
    Platform.LINUX: [
        "uptime",
        "free -m",
        "df -h",
        "systemctl status nginx --no-pager",
        "sudo -n journalctl -u nginx -n 100 --no-pager",
        "sudo -n systemctl restart nginx",
    ],
    Platform.CISCO: [
        "show version",
        "show interfaces status",
        "show mac address-table",
        "configure terminal\ninterface GigabitEthernet1/0/5\nswitchport access vlan 30\nend\n"
        "write memory",
        "configure terminal\ninterface GigabitEthernet1/0/5\nshutdown\nend",
    ],
    Platform.RUIJIE: [
        "show version",
        "show interfaces status",
        "configure terminal\ninterface GigabitEthernet 0/5\nswitchport access vlan 30\nend\nwrite",
    ],
    Platform.ARUBA_CX: [
        "show version",
        "show interface brief",
        "configure terminal\ninterface 1/1/5\nvlan access 30\nend\nwrite memory",
    ],
    Platform.ARUBA_S: ["show version", "show interfaces brief", "show vlans"],
    Platform.WINDOWS: [
        "Get-Volume",
        "Get-Service -Name Spooler",
    ],
    Platform.AD: [
        "Get-ADUser -Identity nguyen.van.a -Properties LockedOut,Enabled,LastLogonDate",
        "Unlock-EveADUser -Identity nguyen.van.a",
    ],
}
