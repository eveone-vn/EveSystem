from datetime import UTC, datetime
from urllib.parse import urlsplit

from django.test import SimpleTestCase

from scans.rules import RULES, read

NOW = datetime(2026, 12, 24, tzinfo=UTC)


def port(number, service="", guess="", tls=False, scripts=None, **more):
    """scripts: tên script thành chữ hiện ra, hoặc phần có cấu trúc."""
    return {
        "port": number,
        "service": service,
        "guess": guess or service,
        "product": "",
        "version": "",
        "is_tls": tls,
        "scripts": shaped(scripts),
    } | more


def shaped(scripts):
    return {
        name: {"text": value if isinstance(value, str) else str(value), "data": value}
        for name, value in (scripts or {}).items()
    }


def host(*ports, scripts=None):
    return {"ip": "10.0.0.5", "ports": list(ports), "scripts": shaped(scripts), "is_cut": False}


def bad(name):
    return {name: {"state": "VULNERABLE", "title": "x"}}


class RuleTests(SimpleTestCase):
    def codes(self, *ports, scripts=None):
        return sorted(read(host(*ports, scripts=scripts), NOW))

    def test_every_rule_can_be_found(self):
        ssh = {
            "kex_algorithms": ["curve25519-sha256", "diffie-hellman-group1-sha1"],
            "encryption_algorithms": ["aes128-ctr", "aes128-cbc", "3des-cbc"],
        }
        weak = host(
            port(23, "telnet"),
            port(21, "ftp", scripts={"ftp-anon": "Anonymous FTP login allowed (FTP code 230)"}),
            port(2121, "ftp"),
            port(514, "shell"),
            port(4786, guess="smart-install"),
            port(22, "ssh", scripts={"ssh2-enum-algos": ssh, "sshv1": "Server supports SSHv1"}),
            port(3389, scripts={"rdp-enum-encryption": "Security layer\n  SSL: SUCCESS"}),
            port(6379, "redis", scripts={"redis-info": {"Version": "8"}}),
            port(27017, scripts={"mongodb-info": "Server status\n  uptime = 7"}),
            port(11211, scripts={"memcached-info": "Process ID: 5"}),
            port(2375, scripts={"docker-version": {"Version": "28"}}),
            port(873, scripts={"rsync-list-modules": "\n  luu-tru\n  anh"}),
            port(5900, scripts={"vnc-info": "WARNING: Server does not require authentication"}),
            port(
                443,
                "http",
                tls=True,
                old_tls=["TLS 1.0"],
                scripts={
                    "sslv2": "SSLv2 supported",
                    "ssl-poodle": bad("CVE-2014-3566"),
                    "ssl-heartbleed": bad("NMAP-1"),
                    "ssl-cert": {"validity": {"notAfter": "2025-01-01T00:00:00"}},
                },
            ),
            scripts={
                "smb-protocols": "NT LM 0.12 (SMBv1) [dangerous, but default]",
                "smb2-security-mode": "Message signing enabled but not required",
                "smb-vuln-ms17-010": bad("CVE-2017-0143"),
            },
        )
        found = read(weak, NOW)
        self.assertEqual(set(found), set(RULES))
        self.assertEqual(found["ssl"], "Cổng 443: SSLv2, SSLv3")
        self.assertEqual(found["ssh-broken"], "Cổng 22: diffie-hellman-group1-sha1, 3des-cbc")
        self.assertEqual(found["cert-over"], "Cổng 443: hết hạn ngày 01/01/2025")

    def test_clean_machine_has_nothing(self):
        clean = [
            port(22, "ssh", scripts={"ssh2-enum-algos": {"kex_algorithms": ["curve25519-sha256"]}}),
            port(23, guess="tcpwrapped"),
            port(990, "ftp", tls=True),
            port(3389, scripts={"rdp-enum-encryption": "CredSSP (NLA): SUCCESS\n RDSTLS: SUCCESS"}),
            port(6379, "redis", scripts={"redis-info": "ERROR: Authentication required"}),
            port(27017, scripts={"mongodb-info": "MongoDB Build info\n version = 4.4\n ok = 0"}),
            port(873, scripts={"rsync-list-modules": "ERROR: Failed to connect"}),
            port(5900, scripts={"vnc-info": "Security types: VNC Authentication (2)"}),
            port(
                443,
                tls=True,
                old_tls=[],
                scripts={
                    "ssl-heartbleed": {"NMAP-1": {"state": "NOT VULNERABLE"}},
                    "ssl-cert": {"validity": {"notAfter": "2027-01-01T00:00:00"}},
                },
            ),
        ]
        signed = {"smb2-security-mode": "Message signing enabled and required"}
        self.assertEqual(self.codes(*clean, scripts=signed), [])

    def test_strange_answers_do_not_break(self):
        for value in ({}, {"validity": None}, {"validity": {"notAfter": "??"}}, "x", []):
            self.assertEqual(self.codes(port(443, scripts={"ssl-cert": value})), [])
        self.assertEqual(self.codes(port(22, scripts={"ssh2-enum-algos": []})), [])

    def test_rules_explain_themselves(self):
        for code, rule in RULES.items():
            with self.subTest(code=code):
                self.assertLess(len(code) + len("scan:d1234567890:"), 200)
                self.assertTrue(rule.why and rule.fix)
                self.assertEqual(urlsplit(rule.link).scheme, "https")
