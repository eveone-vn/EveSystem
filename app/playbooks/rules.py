"""Phân mức lệnh: chỉ đọc, có thay đổi, cấm.

Danh sách cho phép viết theo từng hãng. Lệnh không khớp mẫu nào thì bị từ chối, không đoán.
Bảng cấm được xét trước, chủ yếu để báo đúng lý do, cũng là lớp chặn thứ hai nếu một mẫu
cho phép viết quá rộng.

Mẫu của FortiGate, Cisco, Ruijie, Aruba, Windows viết theo tài liệu, chưa chạy trên thiết bị nào.
"""

import re
from dataclasses import dataclass

from django.db import models


class Platform(models.TextChoices):
    MIKROTIK = "mikrotik", "MikroTik RouterOS 7"
    FORTIGATE = "fortigate", "FortiGate FortiOS"
    LINUX = "linux", "Linux"
    CISCO = "cisco", "Cisco IOS, IOS XE"
    RUIJIE = "ruijie", "Ruijie"
    ARUBA_CX = "aruba-cx", "Aruba AOS-CX"
    ARUBA_S = "aruba-s", "Aruba AOS-S"
    WINDOWS = "windows", "Windows Server"
    AD = "ad", "Active Directory"


class Level(models.TextChoices):
    READ = "read", "Chỉ đọc"
    CHANGE = "change", "Có thay đổi"


class Refused(Exception):
    """Lệnh không được phép. line là số dòng, đếm từ 1."""

    def __init__(self, message, line=1, banned=False):
        super().__init__(message)
        self.message, self.line, self.banned = message, line, banned


@dataclass(frozen=True)
class Checked:
    level: Level
    # Mẫu đã khớp của từng dòng. Điền giá trị thật mà khớp mẫu khác thì giá trị đã đổi nghĩa lệnh.
    rules: tuple
    # Số dòng làm thay đổi cấu hình.
    changes: int


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern
    # read: đọc. change: thay đổi. enter: vào, ra chế độ cấu hình, tự nó không đổi gì.
    does: str
    mode: str
    after: str


START = "exec"
MAX_LINE = 300
# Mọi ký tự khác đều bị từ chối: nháy đơn, chấm phẩy, |, &, $, \, <, >, (), {}, #, ?, !...
# Đây là lớp chặn chung, mẫu của từng hãng còn chặt hơn.
STRANGE = re.compile(r'[^A-Za-z0-9 "=:,./_@+~\[\]-]')

PARTS = {
    "IP": r"(?:\d{1,3}(?:\.\d{1,3}){3}|(?=[^ ]*:)[0-9A-Fa-f:.]{2,45})",
    "NET": r"<IP>(?:/\d{1,3})?",
    # Tên không bắt đầu bằng dấu gạch để không thành tuỳ chọn của lệnh.
    "NAME": r"[A-Za-z0-9][A-Za-z0-9._/-]{0,62}",
    "TEXT": r'"[A-Za-z0-9 =:,./_@+-]{1,120}"',
    "WORDS": r"[A-Za-z0-9][A-Za-z0-9 .,:_/-]{0,79}",
    "COUNT": r"(?:[1-9]|1\d|20)",
    "VLAN": r"(?:[1-9]\d{0,2}|[1-3]\d{3}|40[0-8]\d|409[0-4])",
    # Nhóm, địa chỉ do EveSystem quản. Lệnh thay đổi không đụng được nhóm khác của thiết bị.
    "OURS": r"EVE-[A-Za-z0-9._-]{1,40}",
    "MAC": r"[0-9A-Fa-f]{2,4}(?:[.:-][0-9A-Fa-f]{2,4}){2,5}",
}


def _rules(text, **own):
    """Mỗi dòng gồm: làm gì, chế độ đang đứng, chế độ sau lệnh, mẫu. <TÊN> lấy trong PARTS."""
    parts = PARTS | own
    rules = []
    for line in filter(str.strip, text.splitlines()):
        does, mode, after, pattern = line.split(None, 3)
        while re.search(r"<[A-Z]+>", pattern):
            pattern = re.sub(r"<([A-Z]+)>", lambda found: parts[found[1]], pattern)
        rules.append(Rule(re.compile(pattern), does, mode, after))
    return rules


MIKROTIK = _rules(
    r"""
read   exec exec /system (?:resource|identity|clock|health|routerboard|package) print
read   exec exec /interface (?:(?:ethernet|bridge|bridge port|bridge vlan|bridge host|vlan|bonding) )?print<HOW><FIND>
read   exec exec /interface ethernet monitor <NAME> once
read   exec exec /interface monitor-traffic <NAME> once
read   exec exec /ip (?:address|route|arp|dns|dns cache|neighbor|service|pool|dhcp-client|dhcp-server|dhcp-server lease|dhcp-server network) print<HOW><FIND>
read   exec exec /ip firewall (?:filter|nat|mangle|raw|address-list|connection) print<HOW><FIND>
read   exec exec /ip ipsec (?:active-peers|policy) print
read   exec exec /ppp active print
read   exec exec /log print<FIND>
read   exec exec /ping <IP> count=<COUNT>
read   exec exec /tool traceroute <IP> count=1
change exec exec /ip firewall address-list add list=<OURS> address=<NET>(?: timeout=\d{1,3}[smhdw])?(?: comment=<TEXT>)?
change exec exec /ip firewall address-list remove \[find list=<OURS> address=<NET>\]
change exec exec /interface (?:enable|disable) <NAME>
change exec exec /interface set <NAME> comment=(?:<TEXT>|"")
""",
    HOW=r"(?: (?:detail|stats|brief|terse|count-only))?",
    # Chủ đề nhật ký là danh sách, chỉ tìm được bằng ~.
    FIND=r'(?: where(?: topics~"[a-z]{1,20}"| <NAME>=(?:<NAME>|<NET>|<MAC>|<TEXT>))+)?',
)

FORTIGATE = _rules(
    r"""
read   exec exec get system (?:status|performance status|interface|interface physical|arp|ha status)
read   exec exec get router info routing-table (?:all|details <IP>)
read   exec exec get vpn (?:ipsec tunnel summary|ssl monitor)
read   exec exec get hardware nic <NAME>
read   exec exec get firewall addrgrp "<OURS>"
read   exec exec execute (?:ping|traceroute) <IP>
read   exec exec execute dhcp lease-list
enter  exec addr config firewall address
enter  addr addr-edit edit "<OURS>"
change addr-edit addr-edit set type ipmask
change addr-edit addr-edit set subnet (?:<IP> <IP>|<NET>)
change addr-edit addr-edit set comment <TEXT>
enter  addr-edit addr next
change addr addr delete "<OURS>"
enter  addr exec end
enter  exec group config firewall addrgrp
enter  group group-edit edit "<OURS>"
change group-edit group-edit (?:append|unselect) member "<OURS>"
enter  group-edit group next
enter  group exec end
enter  exec port config system interface
enter  port port-edit edit "<NAME>"
change port-edit port-edit set status (?:up|down)
change port-edit port-edit set description <TEXT>
enter  port-edit port next
enter  port exec end
"""
)

LINUX = _rules(
    r"""
read   exec exec (?:uptime|uname -a|hostnamectl|free -m|df -h|lsblk|ip addr|ip route|ip neigh|timedatectl|who|ss -tln|ss -uln)
read   exec exec cat /etc/os-release
read   exec exec ps -eo pid,user,pcpu,pmem,comm --sort=-(?:pcpu|pmem)
read   exec exec systemctl (?:status|is-active|is-enabled) <UNIT>(?: --no-pager)?
read   exec exec systemctl list-units --failed --no-pager
read   exec exec (?:sudo -n )?journalctl -u <UNIT> -n (?:[1-9]\d?|[1-4]\d\d|500) --no-pager
read   exec exec (?:sudo -n )?journalctl -p (?:err|warning) -n (?:[1-9]\d?|[1-4]\d\d|500) --no-pager
read   exec exec ping -c <COUNT> <IP>
read   exec exec traceroute -n <IP>
change exec exec sudo -n systemctl (?:restart|reload|start|stop) <SERVICE>
""",
    UNIT=r"[A-Za-z0-9][A-Za-z0-9@_-]{0,60}(?:\.service)?",
    # Dừng những dịch vụ này là mất đường vào máy, tắt máy hoặc ngừng chính EveSystem.
    SERVICE=(
        r"(?!(?i:systemd|ssh|network|netplan|ufw|firewalld|nftables|iptables"
        r"|auditd|rsyslog|fail2ban|apparmor|docker|containerd|dbus|reboot|poweroff|halt|kexec|shutdown|rescue|emergency|suspend"
        r"|hibernate|getty|polkit|open-vm-tools|vmtoolsd|qemu-guest|walinuxagent))<UNIT>"
    ),
)

# Cổng vật lý, không nhận Vlan, Loopback, Port-channel, Tunnel hay cả dải cổng.
CISCO_PORT = r"(?:Fast|Gigabit|TwoGigabit|FiveGigabit|TenGigabit|TwentyFiveGig|FortyGigabit|HundredGig)(?:Ethernet|E) ?\d{1,2}(?:/\d{1,3}){0,3}"
_CISCO_LIKE = r"""
enter  exec conf configure terminal
enter  conf port interface <PORT>
change port port description <WORDS>
change port port no description
change port port (?:no )?shutdown
change port port <ACCESS>
change port port no <ACCESSKEY>
enter  port port interface <PORT>
enter  port conf exit
enter  port exec end
enter  conf exec (?:end|exit)
change exec exec <SAVE>
"""
CISCO = _rules(
    r"""
read   exec exec show (?:version|clock|inventory|environment all|processes cpu|memory statistics|logging|power inline)
read   exec exec show interfaces(?: (?:status|description|trunk|counters errors))?
read   exec exec show interfaces <PORT>(?: (?:status|switchport))?
read   exec exec show ip (?:interface brief|route|arp)
read   exec exec show (?:arp|vlan brief|vlan id <VLAN>|spanning-tree summary|etherchannel summary)
read   exec exec show mac address-table(?: address <MAC>| vlan <VLAN>)?
read   exec exec show (?:cdp|lldp) neighbors
read   exec exec ping <IP>
"""
    + _CISCO_LIKE,
    PORT=CISCO_PORT,
    ACCESS="switchport access vlan <VLAN>",
    ACCESSKEY="switchport access vlan",
    SAVE="write memory",
)
RUIJIE = _rules(
    r"""
read   exec exec show (?:version|clock|cpu|memory|logging|arp|vlan|environment)
read   exec exec show interfaces(?: (?:status|description|counters errors))?
read   exec exec show interfaces <PORT>(?: (?:status|switchport))?
read   exec exec show ip (?:interface brief|route)
read   exec exec show mac-address-table(?: address <MAC>| vlan <VLAN>)?
read   exec exec show lldp neighbors
read   exec exec ping <IP>
"""
    + _CISCO_LIKE,
    PORT=CISCO_PORT,
    ACCESS="switchport access vlan <VLAN>",
    ACCESSKEY="switchport access vlan",
    SAVE="write",
)
ARUBA_CX = _rules(
    r"""
read   exec exec show (?:version|system|clock|environment|arp|vlan|vlan <VLAN>|interface brief|lldp neighbor-info|events -r)
read   exec exec show interface <PORT>(?: brief)?
read   exec exec show ip route
read   exec exec show mac-address-table
read   exec exec ping <IP>
"""
    + _CISCO_LIKE,
    PORT=r"\d{1,2}/\d{1,2}/\d{1,2}",
    ACCESS="vlan access <VLAN>",
    ACCESSKEY="vlan access",
    SAVE="write memory",
)
# Dòng cũ dùng cú pháp gán VLAN khác hẳn, chưa biết model nên chỉ mở lệnh đọc.
ARUBA_S = _rules(
    r"""
read   exec exec show (?:version|system|time|arp|vlans|vlans <VLAN>|interfaces brief|mac-address|ip route|logging -r)
read   exec exec show interfaces <PORT>
read   exec exec show lldp info remote-device
read   exec exec ping <IP>
""",
    PORT=r"[A-Z]?\d{1,2}(?:/[A-Z]?\d{1,2})?",
)

WINDOWS = _rules(
    r"""
read   exec exec (?:Get-ComputerInfo|Get-Volume|Get-PhysicalDisk|Get-NetIPConfiguration|Get-NetAdapter|Get-NetRoute|Get-HotFix|Get-Uptime|Get-Date|Get-SmbShare)
read   exec exec Get-Service(?: -Name <NAME>)?
read   exec exec Get-Process(?: -Name <NAME>)?
read   exec exec Get-WinEvent -LogName (?:System|Application) -MaxEvents <COUNT>
read   exec exec Test-NetConnection <IP>(?: -Port \d{1,5})?
""",
)

# Đi qua điểm kết nối JEA trên Domain Controller, lệnh mở khoá có sẵn trong directory/dc/EveJEA.ps1.
AD = _rules(
    r"""
read   exec exec Get-ADUser -Identity <LOGON> -Properties (?:adminCount|LockedOut,Enabled,LastLogonDate)
change exec exec Unlock-EveADUser -Identity <LOGON>
""",
    LOGON=r"[A-Za-z0-9][A-Za-z0-9._-]{0,19}",
)

ALLOWED = {
    Platform.MIKROTIK: MIKROTIK,
    Platform.FORTIGATE: FORTIGATE,
    Platform.LINUX: LINUX,
    Platform.CISCO: CISCO,
    Platform.RUIJIE: RUIJIE,
    Platform.ARUBA_CX: ARUBA_CX,
    Platform.ARUBA_S: ARUBA_S,
    Platform.WINDOWS: WINDOWS,
    Platform.AD: AD,
}

# Bảng cấm: chuỗi từ đứng đầu lệnh. Viết tắt, viết hoa, chèn khoảng trắng vẫn khớp.
_CISCO_BANNED = """
reload | boot | erase | delete | format | copy | archive | configure replace | write erase | debug
| terminal monitor | show running-config | show startup-config | show tech-support | show snmp
| username | enable | no enable | aaa | no aaa | snmp-server | no snmp-server | line | no line
| crypto | no crypto | access-list | no access-list | ip route | no ip route | ip access-list
| no ip access-list | router | no router | vlan | no vlan | no interface | default | spanning-tree
| no spanning-tree | switchport trunk | no switchport trunk | switchport mode | no switchport mode
| channel-group | no channel-group | ip address | no ip address | hostname | telnet | ssh | tftp-server
| event manager | tclsh | guestshell | software | install | request | clear | license | do | setup
"""
BANNED = {
    Platform.MIKROTIK: """
system reboot | system shutdown | system reset-configuration | system backup | system script
| system scheduler | system package update | system package downgrade | system package disable
| system package uninstall | system routerboard upgrade | system routerboard settings
| system identity set | system license | system logging | system ntp | system upgrade | system clock set
| user | password | import | export | file | certificate | container | disk | partitions | radius
| tool fetch | tool sniffer | tool mac-server | tool e-mail | tool netwatch | tool bandwidth-test
| tool flood-ping | tool romon | tool torch | tool sms
| ip service set | ip service enable | ip service disable | ip ssh | ip proxy | ip socks | ip cloud
| ip route add | ip route set | ip route remove | ip route enable | ip route disable
| ip address add | ip address set | ip address remove | ip address enable | ip address disable
| ip dns set | ip dhcp-server add | ip dhcp-server set | ip dhcp-server remove
| ip firewall filter add | ip firewall filter set | ip firewall filter remove
| ip firewall filter enable | ip firewall filter disable | ip firewall filter move
| ip firewall nat add | ip firewall nat set | ip firewall nat remove | ip firewall nat enable
| ip firewall nat disable | ip firewall nat move | ip firewall mangle add | ip firewall mangle set
| ip firewall mangle remove | ip firewall raw add | ip firewall raw set | ip firewall raw remove
| ip firewall address-list set | ip firewall connection remove | ip firewall service-port
| ip ipsec identity | ip ipsec installed-sa | ip ipsec peer | ip ipsec proposal | ip ipsec policy add
| ip ipsec policy set | ip ipsec policy remove | ppp secret | ppp profile | routing | snmp | special-login
| interface bridge add | interface bridge set | interface bridge remove | interface bridge port add
| interface bridge port set | interface bridge port remove | interface bridge vlan add
| interface bridge vlan set | interface bridge vlan remove | interface vlan add | interface vlan set
| interface vlan remove | interface wireguard | interface wifi | interface wireless | interface l2tp-server
| interface pptp-server | interface sstp-server | interface ovpn-server | interface pppoe-client
| execute | run | quit | delay | global | local | put | parse
""",
    Platform.FORTIGATE: """
execute reboot | execute shutdown | execute factoryreset | execute factoryreset2 | execute factoryreset-shutdown
| execute formatlogdisk | execute erase-disk | execute restore | execute backup | execute ssh
| execute telnet | execute cfg | execute ha | execute log delete | execute log delete-all
| execute update-now | execute batch | execute vpn | execute router | execute api-user | execute disk
| execute set-next-reboot | execute usb-disk | execute revision | execute private-encryption-key
| diagnose | show | get system admin | get user | get system snmp | purge | exit
| config system admin | config system accprofile | config system global | config system settings
| config system ha | config system snmp | config system api-user | config system dns
| config system dhcp | config system zone | config system automation-action | config system auto-script
| config system password-policy | config firewall policy | config firewall policy6
| config firewall security-policy | config firewall local-in-policy | config firewall vip
| config firewall ippool | config firewall central-snat-map | config firewall ssl-ssh-profile
| config firewall service | config router | config vpn | config user | config log | config certificate
| config switch-controller | config wireless-controller | config vdom | config global
| set allowaccess | set ip | set password | set vdom | set role | set interface | unset | rename | move | clone
""",
    Platform.LINUX: """
reboot | shutdown | poweroff | halt | init | telinit | kexec | rm | rmdir | mv | cp | dd | mkfs | fdisk
| parted | sfdisk | wipefs | shred | mount | umount | lvremove | vgremove | pvremove | truncate | tee | ln
| chmod | chown | chattr | setfacl | passwd | chpasswd | useradd | userdel | usermod | groupadd | groupdel
| gpasswd | visudo | su | sudo su | sudo -i | sudo -s | sh | bash | dash | zsh | env | eval | exec | command | source
| xargs | nohup | python | python3 | perl | ruby | node | php | awk | sed | vi | vim | nano | ed | find
| curl | wget | nc | ncat | netcat | socat | ssh | scp | sftp | rsync | telnet | ftp | nmap | tcpdump
| apt | apt-get | dpkg | snap | yum | dnf | rpm | pip | iptables | ip6tables | nft | ufw | firewall-cmd
| ip link | ip addr add | ip addr del | ip addr flush | ip route add | ip route del | ip route flush
| ip route replace | ifconfig | nmcli | netplan | kill | killall | pkill | crontab | at | sysctl | modprobe
| rmmod | insmod | docker | podman | kubectl | git | openssl | cat /etc/shadow | cat /etc/passwd
| history | printenv | set | export | systemctl reboot | systemctl poweroff | systemctl halt
| systemctl kexec | systemctl rescue | systemctl emergency | systemctl isolate | systemctl mask
| systemctl unmask | systemctl disable | systemctl enable | systemctl edit | systemctl set-default
| systemctl daemon-reload | systemctl suspend | systemctl hibernate | systemctl kill
""",
    Platform.CISCO: _CISCO_BANNED,
    Platform.RUIJIE: _CISCO_BANNED,
    Platform.ARUBA_CX: """
boot | reload | erase | copy | checkpoint | delete | show running-config | show startup-config
| show tech | show checkpoint | user | user-group | password | no user | no password | aaa | no aaa
| ssh | https-server | no https-server | no ssh | snmp-server | snmpv3 | no snmp-server | no snmpv3
| ip route | no ip route | router | no router | access-list | no access-list | vlan trunk
| no interface | lag | spanning-tree | no spanning-tree | vsf | vsx | start-shell | diagnostics | clear
| ip address | no ip address | hostname | auto-confirm | session-timeout | crypto | write erase | do
| default interface | firmware | top
""",
    Platform.ARUBA_S: """
boot | reload | erase | copy | delete | configure | write | show running-config | show config
| show tech | show snmpv3 | password | no | snmp-server | aaa | crypto | setup | menu | kill | clear
| debug | interface | vlan | ip | hostname | redo | recopy | vsf | licenses | start-shell | update
| telnet | ssh | tftp
""",
    Platform.WINDOWS: """
restart-computer | stop-computer | shutdown | logoff | remove-* | delete-* | clear-* | format-volume
| initialize-disk | set-* | new-* | add-* | disable-* | enable-* | stop-* | start-* | restart-*
| suspend-* | rename-* | move-* | copy-* | reset-* | install-* | uninstall-* | register-* | unregister-*
| invoke-* | iex | icm | iwr | irm | curl | wget | enter-* | import-* | export-* | out-* | write-*
| convertto-* | convertfrom-* | get-content | gc | cat | type | get-credential | get-childitem | gci | ls
| dir | del | erase | rd | rmdir | rm | copy | move | cmd | powershell | pwsh | net | netsh | sc | reg
| bcdedit | diskpart | wmic | cscript | wscript | rundll32 | certutil | bitsadmin | schtasks | ntdsutil
| dsmod | dsrm | dcpromo | gpupdate | get-adserviceaccount | get-bitlockervolume
""",
}
BANNED[Platform.AD] = f"{BANNED[Platform.WINDOWS]} | unlock-adaccount"
BANNED = {
    platform: [entry.split() for entry in " ".join(text.split()).split(" | ")]
    for platform, text in BANNED.items()
}
# Shell không nhận tên lệnh viết tắt, khớp theo đầu chữ sẽ báo nhầm "ps" là "pstree".
WHOLE_WORDS = {Platform.LINUX, Platform.WINDOWS, Platform.AD}


def _said_words(platform, line):
    """Các từ của lệnh để so với bảng cấm, đã bỏ những thứ hay dùng để che."""
    words = line.replace('"', "").lower().split()
    if platform == Platform.MIKROTIK:
        # /system/reboot, :execute đều viết được.
        words = line.replace('"', "").replace("/", " ").replace(":", " ").lower().split()
    if platform == Platform.LINUX:
        while words and (words[0].rsplit("/", 1)[-1] == "sudo" or "=" in words[0]):
            rest = words[1:]
            while rest and rest[0].startswith("-") and rest[0] not in ("-i", "-s"):
                rest = rest[1:]
            if not rest or rest[0] in ("-i", "-s"):
                break
            words = rest
        words[:1] = [word.rsplit("/", 1)[-1] for word in words[:1]]
    if platform in (Platform.WINDOWS, Platform.AD):
        words[:1] = [
            word.replace("/", "\\").rsplit("\\", 1)[-1].removesuffix(".exe") for word in words[:1]
        ]
    return words


def _is(platform, word, banned):
    if banned.endswith("*"):
        return word.startswith(banned[:-1])
    if platform in WHOLE_WORDS:
        return word == banned
    # Một chữ cái thì quá mơ hồ, lệnh đó đằng nào cũng không khớp mẫu cho phép.
    return word == banned or (len(word) > 1 and banned.startswith(word))


def banned_by(platform, line):
    """Mục trong bảng cấm mà lệnh này rơi vào, không có thì trả chuỗi rỗng."""
    words = _said_words(platform, line)
    for entry in BANNED[platform]:
        if len(words) >= len(entry) and all(
            _is(platform, word, part) for word, part in zip(words, entry, strict=False)
        ):
            return " ".join(entry)
    return ""


def tidy(text):
    """Bỏ khoảng trắng thừa ngoài dấu nháy, dòng trống. Phần còn lại là đúng chữ sẽ gửi đi."""
    lines = []
    for line in text.replace("\r\n", "\n").split("\n"):
        pieces = line.split('"')
        pieces[::2] = [re.sub(r"[ \t]+", " ", piece) for piece in pieces[::2]]
        if line := '"'.join(pieces).strip(" \t"):
            lines.append(line)
    return "\n".join(lines)


def check(platform, text):
    """Phân mức một bước, có thể gồm nhiều dòng. Không được phép thì raise Refused."""
    if not text:
        raise Refused("Chưa ghi lệnh")
    mode, matched, level, changes = START, [], Level.READ, 0
    for number, line in enumerate(text.split("\n"), 1):
        # Xét bảng cấm trước ký tự lạ, để "reboot;" báo là lệnh cấm chứ không phải lỗi gõ.
        if entry := banned_by(platform, STRANGE.sub(" ", line)):
            raise Refused(f"Lệnh cấm: {entry}", number, banned=True)
        if strange := STRANGE.search(line):
            shown = strange[0] if strange[0].isprintable() else "ký tự điều khiển"
            raise Refused(f"Ký tự {shown} không được dùng trong lệnh", number)
        if len(line) > MAX_LINE:
            raise Refused(f"Lệnh dài quá {MAX_LINE} ký tự", number)
        number_of_rule = next(
            (
                index
                for index, rule in enumerate(ALLOWED[platform])
                if rule.mode == mode and rule.pattern.fullmatch(line)
            ),
            None,
        )
        if number_of_rule is None:
            raise Refused(
                "Lệnh này không có trong danh sách cho phép. "
                "Viết đủ chữ, không viết tắt, mỗi dòng một lệnh",
                number,
            )
        rule = ALLOWED[platform][number_of_rule]
        mode = rule.after
        matched.append(number_of_rule)
        if rule.does != "read":
            level = Level.CHANGE
        changes += rule.does == "change"
    if mode != START:
        raise Refused("Thiếu lệnh thoát khỏi chế độ cấu hình (end)", number)
    return Checked(level, tuple(matched), changes)
