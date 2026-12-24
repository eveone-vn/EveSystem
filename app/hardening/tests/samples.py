"""Mẫu đạt của từng loại thiết bị. Mẫu không đạt là mẫu đạt sửa một chỗ: (chữ cũ, chữ mới).

Phần MikroTik chép từ bản xuất của RouterOS 7.24.8 chạy trên máy ảo. Các hãng khác viết
theo tài liệu, chưa so với thiết bị thật.
Mọi mật khẩu, địa chỉ ở đây đều bịa.
"""

from connect.models import DeviceAccount

P = DeviceAccount.Platform

FORTIGATE = """\
#config-version=FG100F-7.4.8-FW-build2795-250523:opmode=0:vdom=0:user=eve-doc
config system global
    set admin-https-ssl-versions tlsv1-2 tlsv1-3
    set admintimeout 5
    set hostname "FW-HN"
    set private-data-encryption enable
    set ssl-static-key-ciphers disable
    set timezone "Asia/Ho_Chi_Minh"
end
config system interface
    edit "wan1"
        set vdom "root"
        set ip 203.0.113.2 255.255.255.0
        set allowaccess ping
        set role wan
    next
    edit "lan"
        set vdom "root"
        set ip 10.0.0.1 255.255.255.0
        set allowaccess ping https ssh snmp
        set role lan
    next
end
config system password-policy
    set status enable
end
config system auto-install
    set auto-install-config disable
    set auto-install-image disable
end
config system admin
    edit "trung-qt"
        set trusthost1 10.0.0.0 255.255.255.0
        set accprofile "super_admin"
        set two-factor fortitoken
        set password ENC c2FtcGxlLWtob25nLXBoYWktdGhhdA==
    next
end
config system ntp
    set ntpsync enable
    set type fortiguard
end
config system snmp community
    edit 1
        set name "eve-doc"
        config hosts
            edit 1
                set ip 10.0.0.7 255.255.255.255
            next
        end
    next
end
config system replacemsg-group
    edit "dai"
        set comment "nhieu dong
config system global
    set admintimeout 480
end"
    next
end
config log syslogd setting
    set status enable
    set server "10.0.0.6"
end
config vpn ssl settings
    set ssl-min-proto-ver tls1-2
end
config vpn ipsec phase1-interface
    edit "chi-nhanh"
        set proposal aes256-sha256
        set dhgrp 14 19
    next
end
config firewall policy
    edit 1
        set name "Ra Internet"
        set srcintf "lan"
        set dstintf "wan1"
        set action accept
        set srcaddr "LAN"
        set dstaddr "all"
        set schedule "always"
        set service "HTTP" "HTTPS" "DNS"
    next
    edit 2
        set status disable
        set srcintf "any"
        set dstintf "any"
        set action accept
        set srcaddr "all"
        set dstaddr "all"
        set service "ALL"
    next
end
"""

MIKROTIK = """\
# 2026-12-24 08:12:09 by RouterOS 7.24.8
# system id = GJM2J8JJggF
#
/interface ethernet
set [ find default-name=ether1 ] disable-running-check=no
/snmp community
set [ find default=yes ] read-access=no
add addresses=10.0.0.7/32 authentication-password=abcdefgh12 \\
    encryption-password=abcdefgh34 name=eve security=private
/system logging action
set 3 remote=10.0.0.6
/ip neighbor discovery-settings
set discover-interface-list=none
/ip dhcp-client
add interface=ether1 name=client1
/ip firewall filter
add action=accept chain=input connection-state=established,related
add action=accept chain=input comment="dai quan tri" src-address=10.0.0.0/8
add action=drop chain=input comment="chan phan con lai"
/ip service
set ftp disabled=yes
set ssh available-from=10.0.0.0/8
set telnet disabled=yes
set www disabled=yes
set winbox available-from=10.0.0.0/8,192.0.2.0/24
set api disabled=yes
set api-ssl disabled=yes
/ip ssh
set strong-crypto=yes
/snmp
set enabled=yes
/system logging
add action=remote topics=error
/system ntp client
set enabled=yes
/system ntp client servers
add address=10.0.0.5
/tool bandwidth-server
set enabled=no
/tool mac-server
set allowed-interface-list=none
/tool mac-server mac-winbox
set allowed-interface-list=none
"""

CISCO_IOS = """\
version 17.9
service password-encryption
hostname SW-CORE
enable secret 9 $9$bia.dat.cho.bai.thu
username trung-qt privilege 15 secret 9 $9$bia.dat.cho.bai.thu
no ip http server
ip ssh version 2
no vstack
banner motd ^C
line vty 0 4
 transport input telnet
^C
logging host 10.0.0.6
snmp-server community eve-doc RO EVE
ntp server 10.0.0.5
line con 0
 exec-timeout 10 0
line vty 0 4
 access-class QUAN-TRI in
 exec-timeout 10 0
 transport input ssh
line vty 5 15
 access-class QUAN-TRI in
 transport input none
!
end
"""

CISCO_SB = """\
hostname SW-T2
no passwords complexity min-classes
username trung-qt password encrypted bia-dat-cho-bai-thu privilege 15
ip ssh server
snmp-server server
snmp-server community eve-doc ro 10.0.0.7 view Default
no ip http server
logging host 10.0.0.6
clock source sntp
sntp server 10.0.0.5
interface vlan 1
 ip address 10.0.0.12 255.255.255.0
!
"""

ARUBA_SWITCH = """\
; J9776A Configuration Editor; Created on release #YA.16.11.0010
hostname "SW-T3"
no telnet-server
no web-management
web-management ssl
password manager
ip authorized-managers 10.0.0.0 255.255.255.0 access manager
snmp-server community "eve-doc" operator restricted
logging 10.0.0.6
timesync ntp
ntp unicast
ntp server 10.0.0.5 iburst
vlan 1
   name "DEFAULT_VLAN"
   ip address 10.0.0.13 255.255.255.0
   exit
"""

ARUBA_CX = """\
Current configuration:
!
!Version ArubaOS-CX FL.10.13.1000
hostname SW-CX
cli-session
    timeout 10
password complexity
    minimum-length 12
    history-count 4
    enable
aaa authentication login-attempts 5 lockout-time 300
ntp server 10.0.0.5 prefer
logging 10.0.0.6 vrf mgmt
ssh server vrf mgmt
snmp-server vrf mgmt
snmp-server community eve-doc
    access-level ro
interface mgmt
    no shutdown
"""

RUIJIE = """\
version S5300_RGOS 12.5(4)B0701
hostname SW-RJ
no enable service telnet-server
enable service ssh-server
enable service web-server https
enable secret 5 $1$bia.dat
username trung-qt secret 5 $1$bia.dat
snmp-server community eve-doc ro EVE
logging server 10.0.0.6
ntp server 10.0.0.5
line console 0
 exec-timeout 10
line vty 0 35
 login local
"""

LINUX = """\
### /etc/hostname
may-chu

### /etc/ssh/sshd_config.d/50-cloud-init.conf
PasswordAuthentication no

### /etc/ssh/sshd_config
Include /etc/ssh/sshd_config.d/*.conf
PermitRootLogin no
PasswordAuthentication yes
#PermitEmptyPasswords yes
Match User sao-luu
    PermitRootLogin yes

### EveSystem
# Tình trạng lúc đọc, để kiểm tra bảo mật
tuong-lua-ufw = co
tuong-lua-khac = khong
tu-cap-nhat = co
dong-bo-gio = co
tai-khoan-uid-0 = root
"""

WAN = "set allowaccess ping\n        set role wan"
WINDOWS = """\
# Cài đặt bảo mật của Windows Server
ban-windows = Windows Server 2022 Standard
so-build = 20348
vai-tro = LanmanNT
smb1 = khong-dat
smb-bat-buoc-ky = 1
rdp-tat = 0
rdp-nla = 1
rdp-nla-gpo = khong-dat
llmnr = 0
wdigest = khong-dat
ntlm-muc = 5
tuong-lua-domain = 1
tuong-lua-domain-gpo = khong-dat
tuong-lua-standard = 1
tuong-lua-standard-gpo = khong-dat
tuong-lua-public = 1
tuong-lua-public-gpo = khong-dat
tu-dang-nhap = 0
tu-dang-nhap-co-mat-khau = khong-dat
spooler = 4
tls-1.0 = 0
tls-1.0-tat-san = 1
tls-1.1 = 0
tls-1.1-tat-san = 1
"""

ESXI = """\
# Cài đặt bảo mật của ESXi
ban-esxi = VMware ESXi 8.0.3 build-24280767
quan-ly-boi-vcenter = co
lockdown = lockdownNormal
Security.AccountLockFailures = 5
Security.AccountUnlockTime = 900
UserVars.ESXiShellInteractiveTimeOut = 600
UserVars.ESXiShellTimeOut = 600
UserVars.DcuiTimeOut = 600
Syslog.global.logHost = udp://10.0.0.9:514
dich-vu-TSM = dung
dich-vu-TSM-tu-bat = off
dich-vu-TSM-SSH = dung
dich-vu-TSM-SSH-tu-bat = off
dich-vu-slpd = dung
dich-vu-slpd-tu-bat = off
dich-vu-ntpd = chay
dich-vu-ntpd-tu-bat = on
may-chu-gio = 10.0.0.1
"""

SAMPLES = {
    P.FORTIGATE: (
        FORTIGATE,
        {
            "quan-tri-khong-ma-hoa": ("ping https ssh snmp", "ping https ssh snmp http"),
            "quan-tri-tu-internet": (WAN, WAN.replace("ping", "ping https")),
            "trusted-hosts": ("        set trusthost1 10.0.0.0 255.255.255.0\n", ""),
            "hai-lop": ("        set two-factor fortitoken\n", ""),
            "ten-admin": ('edit "trung-qt"', 'edit "admin"'),
            "het-phien": ("admintimeout 5\n", "admintimeout 480\n"),
            "khoa-khi-sai": ("    set admintimeout 5\n", "    set admin-lockout-threshold 10\n"),
            "strong-crypto": ("    set admintimeout 5\n", "    set strong-crypto disable\n"),
            "ssl-static-key": ("    set ssl-static-key-ciphers disable\n", ""),
            "admin-tls-cu": ("versions tlsv1-2", "versions tlsv1-1 tlsv1-2"),
            "usb-tu-nap": ("    set auto-install-image disable\n", ""),
            "ma-hoa-bi-mat": ("    set private-data-encryption enable\n", ""),
            "quy-tac-mat-khau": ("password-policy\n    set status enable\n", "password-policy\n"),
            "policy-mo-het": (
                'set srcaddr "LAN"\n        set dstaddr "all"\n        set schedule "always"\n'
                '        set service "HTTP" "HTTPS" "DNS"',
                'set srcaddr "all"\n        set dstaddr "all"\n        set service "ALL"',
            ),
            "policy-any-interface": ('set srcintf "lan"', 'set srcintf "any"'),
            "snmp-cong-khai": ('set name "eve-doc"', 'set name "public"'),
            # Có community nào là còn dùng SNMP v2c, mẫu đạt thì không có mục này.
            "snmp-v1-v2c": ("set timezone", "set timezone"),
            "ssl-vpn-tls-cu": ("proto-ver tls1-2", "proto-ver tls1-0"),
            "ipsec-yeu": ("aes256-sha256", "aes256-sha256 3des-sha1"),
            "dong-bo-gio": ("ntpsync enable", "ntpsync disable"),
            "nhat-ky-ra-ngoai": ('    set status enable\n    set server "10.0.0.6"\n', ""),
        },
    ),
    P.MIKROTIK: (
        MIKROTIK,
        {
            "dich-vu-khong-ma-hoa": ("set telnet disabled=yes\n", ""),
            "dich-vu-khong-gioi-han": ("set ssh available-from=10.0.0.0/8\n", ""),
            "chan-input": (
                "add action=drop chain=input",
                "add action=drop disabled=yes chain=input",
            ),
            "dns-mo": (
                'add action=drop chain=input comment="chan phan con lai"\n',
                "/ip dns\nset allow-remote-requests=yes\n",
            ),
            "mac-server": ("/tool mac-server\nset allowed-interface-list=none\n", ""),
            "neighbor-discovery": ("interface-list=none\n/ip dhcp", "interface-list=all\n/ip dhcp"),
            "bandwidth-server": ("/tool bandwidth-server\nset enabled=no\n", ""),
            "ssh-yeu": ("set strong-crypto=yes", ""),
            "socks": ("/ip ssh\n", "/ip socks\nset enabled=yes\n/ip ssh\n"),
            "web-proxy": ("/ip ssh\n", "/ip proxy\nset enabled=yes\n/ip ssh\n"),
            "upnp": ("/ip ssh\n", "/ip upnp\nset enabled=yes\n/ip ssh\n"),
            "smb": ("/ip ssh\n", "/ip smb\nset enabled=yes\n/ip ssh\n"),
            "snmp-cong-khai": ("set [ find default=yes ] read-access=no\n", ""),
            "snmp-khong-gioi-han": ("addresses=10.0.0.7/32", "addresses=::/0"),
            "dong-bo-gio": ("/system ntp client\nset enabled=yes\n", ""),
            "nhat-ky-ra-ngoai": ("add action=remote topics=error\n", ""),
        },
    ),
    P.CISCO_IOS: (
        CISCO_IOS,
        {
            "telnet": (" transport input ssh", " transport input telnet ssh"),
            "vty-khong-acl": (
                " access-class QUAN-TRI in\n exec-timeout 10 0\n",
                " exec-timeout 10 0\n",
            ),
            "het-phien": ("line con 0\n exec-timeout 10 0", "line con 0\n exec-timeout 0 0"),
            "enable-secret": ("enable secret 9 $9$bia.dat.cho.bai.thu", "enable password 7 0822"),
            "username-password": ("privilege 15 secret 9 ", "privilege 15 password 7 "),
            "che-mat-khau": ("service password-encryption", "no service password-encryption"),
            "http": ("no ip http server", "ip http server"),
            "ssh-1": None,
            "snmp-cong-khai": ("community eve-doc", "community public"),
            "snmp-ghi": ("eve-doc RO", "eve-doc RW"),
            "snmp-khong-acl": ("eve-doc RO EVE", "eve-doc RO"),
            "smart-install": None,
            "nhat-ky-ra-ngoai": ("logging host 10.0.0.6\n", ""),
            "dong-bo-gio": ("ntp server 10.0.0.5\n", ""),
        },
    ),
    P.CISCO_SB: (
        CISCO_SB,
        {
            "telnet": ("ip ssh server", "ip telnet server"),
            "http": ("no ip http server\n", ""),
            "mat-khau-manh": ("complexity min-classes", "complexity enable"),
            "snmp-cong-khai": ("community eve-doc", "community public"),
            "snmp-ghi": ("eve-doc ro", "eve-doc rw"),
            "snmp-khong-gioi-han": ("ro 10.0.0.7 view", "ro view"),
            "nhat-ky-ra-ngoai": ("logging host 10.0.0.6\n", ""),
            "dong-bo-gio": ("sntp server 10.0.0.5\n", ""),
        },
    ),
    P.ARUBA_SWITCH: (
        ARUBA_SWITCH,
        {
            "telnet": ("no telnet-server\n", ""),
            "http": ("no web-management\n", ""),
            "mat-khau-manager": None,
            "gioi-han-quan-tri": ("ip authorized-managers 10.0.0.0 255.255.255.0 access", ";"),
            "snmp-cong-khai": ('"eve-doc"', '"public"'),
            "snmp-ghi": ("operator restricted", "unrestricted"),
            "nhat-ky-ra-ngoai": ("logging 10.0.0.6\n", ""),
            "dong-bo-gio": (
                "ntp unicast\nntp server 10.0.0.5 iburst\n",
                "",
            ),
        },
    ),
    P.ARUBA_CX: (
        ARUBA_CX,
        {
            "telnet": ("ssh server vrf mgmt", "telnet server vrf mgmt"),
            "snmp-cong-khai": ("community eve-doc", "community public"),
            "snmp-ghi": ("access-level ro", "access-level rw"),
            "mat-khau-manh": ("    history-count 4\n    enable\n", ""),
            "khoa-khi-sai": ("aaa authentication login-attempts 5 lockout-time 300\n", ""),
            "het-phien": ("timeout 10", "timeout 0"),
            "nhat-ky-ra-ngoai": ("logging 10.0.0.6 vrf mgmt\n", ""),
            "dong-bo-gio": ("ntp server 10.0.0.5 prefer\n", ""),
        },
    ),
    P.RUIJIE: (
        RUIJIE,
        {
            "telnet": ("no enable service telnet-server", "enable service telnet-server"),
            "http": ("web-server https", "web-server"),
            "enable-secret": ("enable secret 5 $1$bia.dat\n", ""),
            "username-password": ("trung-qt secret 5", "trung-qt password 7"),
            "het-phien": ("exec-timeout 10", "exec-timeout 0"),
            "snmp-cong-khai": ("community eve-doc", "community 0 public"),
            "snmp-ghi": ("eve-doc ro", "eve-doc rw"),
            "nhat-ky-ra-ngoai": ("logging server 10.0.0.6\n", ""),
            "dong-bo-gio": ("ntp server 10.0.0.5\n", ""),
        },
    ),
    P.LINUX: (
        LINUX,
        {
            "ssh-root": ("PermitRootLogin no", "PermitRootLogin yes"),
            "ssh-mat-khau": ("PasswordAuthentication no\n", ""),
            "ssh-rong": ("#PermitEmptyPasswords", "PermitEmptyPasswords"),
            "tuong-lua": ("ufw = co", "ufw = khong"),
            "tu-cap-nhat": ("cap-nhat = co", "cap-nhat = khong"),
            "uid-0": ("uid-0 = root\n", "uid-0 = root\ntai-khoan-uid-0 = hacker\n"),
            "dong-bo-gio": ("bo-gio = co", "bo-gio = khong"),
        },
    ),
    P.WINDOWS: (
        WINDOWS,
        {
            "smb1": ("smb1 = khong-dat", "smb1 = 1"),
            "smb-ky": ("smb-bat-buoc-ky = 1", "smb-bat-buoc-ky = 0"),
            "rdp-nla": ("rdp-nla-gpo = khong-dat", "rdp-nla-gpo = 0"),
            "tuong-lua": ("tuong-lua-public = 1", "tuong-lua-public = 0"),
            "tu-dang-nhap": ("co-mat-khau = khong-dat", "co-mat-khau = co"),
            "wdigest": ("wdigest = khong-dat", "wdigest = 1"),
            "ntlm-cu": ("ntlm-muc = 5", "ntlm-muc = khong-dat"),
            "llmnr": ("llmnr = 0", "llmnr = khong-dat"),
            "spooler-dc": ("spooler = 4", "spooler = 2"),
            "tls-cu": ("tls-1.0 = 0", "tls-1.0 = khong-dat"),
        },
    ),
    P.ESXI: (
        ESXI,
        {
            "ssh-shell": ("TSM-SSH = dung", "TSM-SSH = chay"),
            "slp": ("slpd = dung", "slpd = chay"),
            "lockdown": ("lockdownNormal", "lockdownDisabled"),
            "khoa-khi-sai": ("LockFailures = 5", "LockFailures = 0"),
            "het-phien": ("ShellTimeOut = 600", "ShellTimeOut = 0"),
            "nhat-ky-ra-ngoai": ("logHost = udp://10.0.0.9:514", "logHost = "),
            "dong-bo-gio": ("may-chu-gio = 10.0.0.1\n", ""),
        },
    ),
}
