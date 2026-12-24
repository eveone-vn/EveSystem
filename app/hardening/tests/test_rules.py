import re

from django.test import SimpleTestCase

from hardening.check import run
from hardening.models import State
from hardening.rules import BOOK
from hardening.rules.nas import MANUAL

from .samples import SAMPLES, P


def state(platform, text, code):
    return run(platform, text)[code]["state"]


class RuleTests(SimpleTestCase):
    def test_good_sample_passes_every_rule(self):
        for platform, (good, bad) in SAMPLES.items():
            for code, row in run(platform, good).items():
                if code == "snmp-v1-v2c":
                    continue  # Mẫu có community để thử các mục SNMP khác.
                with self.subTest(platform=platform, code=code):
                    self.assertEqual(row["state"], State.GOOD, row["notes"])
                    self.assertIn(code, bad)

    def test_bad_sample_fails_its_rule(self):
        for platform, (good, bad) in SAMPLES.items():
            self.assertEqual(set(bad), {rule.code for rule in BOOK[platform][1]})
            for code, change in bad.items():
                if change is None:
                    continue
                with self.subTest(platform=platform, code=code):
                    self.assertIn(change[0], good)
                    row = run(platform, good.replace(*change))[code]
                    self.assertEqual(row["state"], State.BAD)
                    self.assertTrue(row["notes"])

    def test_rules_say_why_and_where(self):
        books = [*BOOK.items(), *((name, (None, rules, "nas")) for name, rules in MANUAL.items())]
        for platform, (_, rules, limit) in books:
            self.assertTrue(limit)
            self.assertEqual(len(rules), len({rule.code for rule in rules}))
            for rule in rules:
                with self.subTest(platform=platform, code=rule.code):
                    self.assertTrue(re.fullmatch(r"[a-z0-9-]{3,40}", rule.code))
                    self.assertTrue(rule.link.startswith("https://") and len(rule.link) <= 300)
                    self.assertLessEqual(len(rule.title), 200)
                    self.assertTrue(rule.why and rule.fix)

    def test_not_sure_is_not_a_failure(self):
        ios, aruba = SAMPLES[P.CISCO_IOS][0], SAMPLES[P.ARUBA_SWITCH][0]
        ruijie, linux = SAMPLES[P.RUIJIE][0], SAMPLES[P.LINUX][0]
        windows = SAMPLES[P.WINDOWS][0]
        new_windows = windows.replace("20348", "26100").replace(
            "tls-1.0 = 0", "tls-1.0 = khong-dat"
        )
        hidden = linux + "khong-doc-duoc = /etc/ssh/sshd_config.d/60-an.conf\n"
        for platform, text, code in (
            (P.CISCO_IOS, ios.replace("ip ssh version 2\n", ""), "ssh-1"),
            (P.CISCO_IOS, ios.replace("no vstack\n", ""), "smart-install"),
            (P.CISCO_IOS, ios.replace(" transport input ssh\n", ""), "telnet"),
            (P.ARUBA_SWITCH, aruba.replace("password manager\n", ""), "mat-khau-manager"),
            (P.RUIJIE, ruijie.replace("enable service web-server https\n", ""), "http"),
            (P.RUIJIE, ruijie.replace("eve-doc ro", "7 0a1b2c ro"), "snmp-cong-khai"),
            (P.LINUX, hidden, "ssh-root"),
            (P.LINUX, "### /etc/hostname\nmay\n", "ssh-root"),
            (P.LINUX, "### /etc/hostname\nmay\n", "tuong-lua"),
            (
                P.WINDOWS,
                windows.replace("wdigest = khong-dat", "wdigest = khong-doc-duoc"),
                "wdigest",
            ),
            (P.WINDOWS, new_windows, "tls-cu"),
            (P.ESXI, "ban-esxi = VMware ESXi 8.0.3\n", "het-phien"),
            (P.FORTIGATE, "config system dns\n    set primary 1.1.1.1\nend\n", "het-phien"),
        ):
            with self.subTest(code=code):
                self.assertEqual(state(platform, text, code), State.UNKNOWN)

    def test_unused_feature_is_skipped(self):
        good = SAMPLES[P.MIKROTIK][0].replace("/snmp\nset enabled=yes\n", "")
        self.assertEqual(state(P.MIKROTIK, good, "snmp-cong-khai"), State.NOT_USED)

    def test_windows_depends_on_version_and_role(self):
        text = SAMPLES[P.WINDOWS][0]
        old = text.replace("so-build = 20348", "so-build = 14393")
        self.assertEqual(state(P.WINDOWS, old, "smb1"), State.BAD)
        member = text.replace("LanmanNT", "ServerNT").replace("spooler = 4", "spooler = 2")
        self.assertEqual(state(P.WINDOWS, member, "spooler-dc"), State.NOT_USED)
        closed = text.replace("rdp-tat = 0", "rdp-tat = 1")
        self.assertEqual(state(P.WINDOWS, closed, "rdp-nla"), State.NOT_USED)

    def test_esxi_alone_does_not_need_lockdown(self):
        alone = SAMPLES[P.ESXI][0].replace("vcenter = co", "vcenter = khong")
        self.assertEqual(state(P.ESXI, alone, "lockdown"), State.NOT_USED)

    def test_vdom_and_odd_text(self):
        """Nhiều VDOM thì mỗi VDOM một bộ policy. Chữ trong nháy kép không phải là lệnh."""
        bad = SAMPLES[P.FORTIGATE][1]["policy-any-interface"]
        policy = SAMPLES[P.FORTIGATE][0].replace(*bad).partition("config firewall policy")[2]
        text = f"config vdom\nedit root\nconfig firewall policy{policy}next\nend\n"
        found = run(P.FORTIGATE, text)["policy-any-interface"]
        self.assertEqual((found["state"], len(found["notes"])), (State.BAD, 1))

    def test_mikrotik_drop_must_cover_the_rest(self):
        good = SAMPLES[P.MIKROTIK][0]
        for extra in ("connection-state=invalid", "src-address-list=den", "src-address=192.0.2.9"):
            text = good.replace("drop chain=input", f"drop chain=input {extra}")
            self.assertEqual(state(P.MIKROTIK, text, "chan-input"), State.BAD, extra)

    def test_old_routeros(self):
        text = (
            "# dec/24/2026 08:00:00 by RouterOS 6.49.18\n/ip service\nset telnet disabled=yes\n"
            "set ftp disabled=yes\nset www disabled=yes\nset api disabled=yes\n"
            "set ssh address=10.0.0.0/8\nset winbox address=10.0.0.0/8\n"
        )
        rows = run(P.MIKROTIK, text)
        self.assertEqual(rows["dich-vu-khong-gioi-han"]["state"], State.GOOD)
        self.assertEqual(rows["dich-vu-khong-ma-hoa"]["state"], State.GOOD)

    def test_notes_hide_secrets(self):
        ios = SAMPLES[P.CISCO_IOS][0].replace(
            "username trung-qt privilege 15 secret 9 $9$bia.dat.cho.bai.thu",
            "username trung-qt privilege 15 password 0 MatKhauRo-2026",
        )
        forti = SAMPLES[P.FORTIGATE][0].replace('name "eve-doc"', 'name "public"')
        notes = run(P.CISCO_IOS, ios)["username-password"]["notes"]
        self.assertIn("Dòng 5: username", notes[0])
        self.assertNotIn("MatKhauRo", str(run(P.CISCO_IOS, ios)))
        self.assertNotIn("c2FtcGxl", str(run(P.FORTIGATE, forti)))

    def test_one_broken_rule_does_not_stop_others(self):
        text = SAMPLES[P.FORTIGATE][0].replace("admintimeout 5\n", "admintimeout nam\n")
        with self.assertLogs("eve.hardening", "ERROR") as logs:
            rows = run(P.FORTIGATE, text)
        self.assertEqual(rows["het-phien"]["state"], State.UNKNOWN)
        self.assertEqual(rows["trusted-hosts"]["state"], State.GOOD)
        self.assertNotIn("nam", logs.output[0].rpartition("(")[2])
