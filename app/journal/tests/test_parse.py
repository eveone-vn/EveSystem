import re
from dataclasses import replace
from datetime import UTC, datetime
from unittest import TestCase

from connect.models import DeviceAccount
from journal.parse import WANTED, Found, can_read, read
from logs import store

Platform = DeviceAccount.Platform
MIKROTIK, FORTI = Platform.MIKROTIK, Platform.FORTIGATE
FORTI_HEAD = 'date=2026-12-24 time=10:00:00 devname="FG" type="event" subtype="system" '
# (loại thiết bị, dòng, loại, tài khoản, địa chỉ, cách vào)
LINES = [
    # RouterOS 7.24.8 thật
    (
        MIKROTIK,
        "system,info,account user anh-trung logged in from 172.30.0.1 via ssh",
        *("vao", "anh-trung", "172.30.0.1", "SSH"),
    ),
    (
        MIKROTIK,
        "system,info,account user eve-backup logged out from 172.30.0.4 via ssh",
        *("ra", "eve-backup", "172.30.0.4", "SSH"),
    ),
    (
        MIKROTIK,
        "system,info address list entry changed by ssh-cmd:anh-trung@172.30.0.1/action:1 "
        "(/ip firewall address-list set *1 address=10.9.9.8)",
        *("doi", "anh-trung", "172.30.0.1", "SSH"),
    ),
    (
        MIKROTIK,
        "system,info undo: address list entry changed by ssh-cmd:admin@172.30.0.1 (/ip x)",
        *("doi", "admin", "172.30.0.1", "SSH"),
    ),
    (
        MIKROTIK,
        "system,info filter rule added by winbox-4.0/tcp-msg(winbox):admin@10.0.0.5/terminal (*1)",
        *("doi", "admin", "10.0.0.5", "Winbox"),
    ),
    (MIKROTIK, "system,info route changed by admin", "doi", "admin", "", ""),
    # Theo tài liệu hãng
    (
        FORTI,
        FORTI_HEAD + 'logdesc="Admin login successful" user="admin" ui="https(10.1.1.5)" '
        'srcip=10.1.1.5 action="login" status="success"',
        *("vao", "admin", "10.1.1.5", "Web GUI"),
    ),
    (
        FORTI,
        FORTI_HEAD + 'user="admin" ui="ssh(10.1.1.5)" action="logout" status="success"',
        *("ra", "admin", "10.1.1.5", "SSH"),
    ),
    (
        FORTI,
        FORTI_HEAD + 'user="trung" ui="GUI(10.1.1.5)" action="Edit" cfgpath="firewall.policy" '
        'cfgobj="8" cfgattr="dstintf[port1->port2]"',
        *("doi", "trung", "10.1.1.5", "Web GUI"),
    ),
    (
        Platform.CISCO_IOS,
        "46: SW1: %SEC_LOGIN-5-LOGIN_SUCCESS: Login Success [user: admin] [Source: 10.1.1.5] "
        "[localport: 22] at 18:46:11 UTC Mon Mar 1 1993",
        *("vao", "admin", "10.1.1.5", ""),
    ),
    (
        Platform.CISCO_IOS,
        "%SYS-5-CONFIG_I: Configured from console by admin on vty0 (10.1.1.5)",
        *("doi", "admin", "10.1.1.5", "Cổng console"),
    ),
    (
        Platform.CISCO_IOS,
        "%SYS-5-CONFIG_I: Configured from console by vty2 (10.34.195.36)",
        *("doi", "", "10.34.195.36", ""),
    ),
    (
        Platform.CISCO_IOS,
        "%PARSER-5-CFGLOG_LOGGEDCMD: User:admin  logged command:interface Gi0/1",
        *("doi", "admin", "", ""),
    ),
    (
        Platform.CISCO_SB,
        "%AAA-I-CONNECT: New http connection for user cisco, source 192.168.1.5 destination "
        "192.168.1.254 ACCEPTED",
        *("vao", "cisco", "192.168.1.5", ""),
    ),
    (
        Platform.CISCO_SB,
        "%COPY-I-FILECPY: Files Copy - source URL running-config destination URL startup-config",
        *("doi", "", "", ""),
    ),
    (
        Platform.ARUBA_SWITCH,
        "auth:  ST1-CMDR: User 'admin' logged in from 1.2.3.4 to SSH session",
        *("vao", "admin", "1.2.3.4", "SSH"),
    ),
    (
        Platform.ARUBA_CX,
        "Event|4701|LOG_INFO|||User user1 added user2 with role user_role",
        *("doi", "user1", "", ""),
    ),
    (
        Platform.ARUBA_CX,
        "Event|4605|LOG_INFO|AMM|-|Session ended for user test-user, session abc",
        *("ra", "test-user", "", ""),
    ),
    (
        Platform.RUIJIE,
        "%LOGIN-5-LOGIN_SUCCESS: User login from vty0(192.168.1.9) OK.",
        *("vao", "", "192.168.1.9", ""),
    ),
    (
        Platform.RUIJIE,
        "%SYS-5-CONFIG_I: Configured from console by vty0 (192.168.1.9)",
        *("doi", "", "", ""),
    ),
    (
        Platform.LINUX,
        "Accepted password for root from 10.1.1.5 port 5555 ssh2",
        *("vao", "root", "10.1.1.5", "SSH"),
    ),
]


class ParseTests(TestCase):
    def test_known_lines(self):
        for platform, line, kind, user, address, via in LINES:
            with self.subTest(line=line):
                found = read(platform, line)
                self.assertIsInstance(found, Found)
                self.assertEqual(
                    (found.kind, found.user, found.address, found.via), (kind, user, address, via)
                )
                # Kho nhật ký phải lọc ra được đúng dòng này.
                self.assertRegex(line, re.compile(WANTED))

    def test_other_lines_are_left_out(self):
        for platform, line in (
            (MIKROTIK, "system,error,critical login failure for user admin from 1.2.3.4 via ssh"),
            (MIKROTIK, "dhcp,info client1 on ether1 got IP address 10.0.2.15"),
            (FORTI, FORTI_HEAD + 'user="x" ui="ssh(1.1.1.1)" action="login" status="failed"'),
            (FORTI, 'type="traffic" subtype="forward" action="login" status="success"'),
            (Platform.LINUX, "Failed password for root from 10.1.1.5 port 5555 ssh2"),
            (Platform.WINDOWS, "user admin logged in from 1.2.3.4 via ssh"),
        ):
            with self.subTest(line=line):
                self.assertIsNone(read(platform, line))
        self.assertFalse(can_read(Platform.WINDOWS))
        self.assertTrue(can_read(FORTI))

    def test_topics_are_not_part_of_the_text(self):
        found = read(MIKROTIK, "system,info filter rule added by admin (*1 = /ip firewall)")
        self.assertEqual(found.text, "filter rule added by admin (*1 = /ip firewall)")

    def test_secrets_are_hidden_and_text_is_short(self):
        line = "system,info ppp secret changed by admin (/ppp secret set x password=Sieu-Mat-9 y)"
        self.assertNotIn("Sieu-Mat-9", read(MIKROTIK, line).text)
        self.assertLessEqual(len(read(MIKROTIK, f"a added by admin {'x' * 9000}").text), 300)

    def test_long_lines_are_quick(self):
        for platform, *_ in LINES:
            for text in ("user " * 2000, "Configured from " * 500, "a=" * 5000, "' User '" * 900):
                read(platform, text)


class WrongPasswordTests(TestCase):
    def test_failed_logins_of_each_vendor(self):
        for line in (
            "system,error,critical login failure for user admin from 10.0.0.9 via winbox",
            'logdesc="Admin login failed" action="login" ui="https(10.0.0.9)" status="failed"',
            "%SEC_LOGIN-4-LOGIN_FAILED: Login failed [user: admin] [Source: 10.0.0.9]",
            "%AAA-W-REJECT: New http connection, source 10.0.0.9 REJECTED",
            "Failed password for invalid user root from 10.0.0.9 port 51000 ssh2",
        ):
            with self.subTest(line=line):
                self.assertRegex(line, store.WRONG)

    def test_good_logins_are_not_counted(self):
        for line in (
            "system,info,account user admin logged in from 10.0.0.9 via winbox",
            'logdesc="Admin login successful" action="login" status="success"',
            "%SEC_LOGIN-5-LOGIN_SUCCESS: Login Success [user: admin] [Source: 10.0.0.9]",
            "Accepted password for root from 10.0.0.9 port 51000 ssh2",
        ):
            with self.subTest(line=line):
                self.assertNotRegex(line, store.WRONG)

    def test_head_that_the_store_cut_off_is_put_back(self):
        at = datetime(2026, 12, 25, tzinfo=UTC)
        line = store.Line("", at, "10.0.0.1", "Configured from console", "%SYS-5-CONFIG_I")
        self.assertEqual(line.whole, "%SYS-5-CONFIG_I: Configured from console")
        self.assertEqual(replace(line, app="sshd").whole, "Configured from console")
