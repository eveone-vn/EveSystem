"""Đọc dòng syslog: ai vừa đăng nhập, đăng xuất, sửa cấu hình thiết bị.

Mẫu của MikroTik lấy từ RouterOS 7.24.8 thật. Mẫu của các hãng khác theo tài liệu, chưa thử trên
thiết bị thật. Dòng không nhận ra thì bỏ qua, lần đọc mỗi đêm vẫn thấy thay đổi.
"""

import ipaddress
import re
from dataclasses import dataclass

from connect.models import DeviceAccount
from masking.secrets import redact

Platform = DeviceAccount.Platform
LOGIN, LOGOUT, EDIT = "vao", "ra", "doi"
MOST, LONGEST = 300, 1000
# Lọc ngay trong kho nhật ký, chỉ những dòng này được đưa ra ngoài.
WANTED = "|".join(
    (
        r"logged (?:in|out)",
        r"\b(?:added|changed|removed|moved) by ",
        r"\bcfgpath=",
        r'\baction="log(?:in|out)"',
        r"LOGIN_SUCCESS",
        r"SYS-\d-(?:CONFIG_I|LOGOUT)",
        r"CFGLOG_LOGGEDCMD",
        r"CLI-\d-EXEC_CMD",
        r"AAA-I-(?:DIS)?CONNECT",
        r"COPY-I-FILECPY",
        r"\bSME \S+ from ",
        r"(?i:config\S* (?:has )?(?:been )?(?:changed|saved))",
        r"[Ss]ession (?:started|created|ended) for user ",
        r"^User \S+ (?:added|removed|changed|modified|updated) ",
        r"\|User \S+ (?:added|removed|changed|modified|updated) ",
        r"Accepted \S+ for ",
        r"sshd:session\): session closed",
    )
)
WAYS = {
    "winbox": "Winbox",
    "ssh": "SSH",
    "ssh-cmd": "SSH",
    "telnet": "Telnet",
    "web": "Web GUI",
    "www": "Web GUI",
    "http": "Web GUI",
    "https": "Web GUI",
    "gui": "Web GUI",
    "webfig": "Web GUI",
    "web-ui": "Web GUI",
    "jsconsole": "CLI trong Web GUI",
    "console": "Cổng console",
    "local": "Cổng console",
    "api": "API",
    "rest-api": "API",
    "rest": "API",
}


@dataclass(frozen=True)
class Found:
    kind: str
    user: str = ""
    address: str = ""
    via: str = ""
    text: str = ""


def _ip(text):
    try:
        return str(ipaddress.ip_address((text or "").strip("()[],")))
    except ValueError:
        return ""


def _via(text):
    name = (text or "").lower()
    if name in WAYS:
        return WAYS[name]
    return next((way for key, way in WAYS.items() if name.startswith(key)), "")


def _found(kind, user="", address="", via="", text=""):
    return Found(
        kind,
        (user or "").strip(" '\"")[:64],
        _ip(address),
        _via(via),
        redact(text or "").strip()[:MOST],
    )


def _rules(*rules):
    """[(loại, mẫu)] với các nhóm tên: user, ip, via, text."""
    return [(kind, re.compile(pattern)) for kind, pattern in rules]


# by winbox-4.0/tcp-msg(winbox):admin@10.0.0.5/terminal, by ssh-cmd:admin@10.0.0.5, by admin
ACTOR = r"by (?:(?P<via>[a-z-]+)[^\s:]*:)?(?P<user>[^\s@/(]+)(?:@(?P<ip>[0-9a-fA-F.:]+))?"
SSHD = (
    (LOGIN, r"Accepted \S+ for (?P<user>\S+) from (?P<ip>\S+) port \d+ (?P<via>ssh)"),
    (LOGOUT, r"sshd:session\): session closed for user (?P<user>\S+)"),
)
RULES = {
    Platform.MIKROTIK: _rules(
        (LOGIN, r"\buser (?P<user>.{1,64}?) logged in(?: from (?P<ip>\S+))? via (?P<via>\S+)"),
        (LOGOUT, r"\buser (?P<user>.{1,64}?) logged out(?: from (?P<ip>\S+))? via (?P<via>\S+)"),
        (EDIT, rf"(?:^\S+,\S+ )?(?P<text>[^,]{{1,80}} (?:added|changed|removed|moved) {ACTOR}.*)"),
    ),
    Platform.CISCO_IOS: _rules(
        (LOGIN, r"LOGIN_SUCCESS: .*?\[user: (?P<user>.*?)\] \[Source: (?P<ip>.*?)\]"),
        (LOGOUT, r"SYS-\d-LOGOUT: User (?P<user>\S+) has exited .*?\((?P<ip>[\d.]+)\)"),
        (EDIT, r"CFGLOG_LOGGEDCMD: User:(?P<user>\S+)\s+logged command:(?P<text>.*)"),
        (
            EDIT,
            r"SYS-\d-CONFIG_I: (?P<text>Configured from (?P<via>\S+) by "
            r"(?!vty|tty|con)(?P<user>\S+)(?: on \S+)?(?: \((?P<ip>[^)]*)\))?)",
        ),
        (EDIT, r"SYS-\d-CONFIG_I: (?P<text>Configured from .*?(?:\((?P<ip>[^)]*)\))?)$"),
    ),
    Platform.CISCO_SB: _rules(
        (LOGIN, r"AAA-I-CONNECT: .*?user (?P<user>[^\s,]+).*?source (?P<ip>\S+).*ACCEPTED"),
        (LOGOUT, r"AAA-I-DISCONNECT: .*?user (?P<user>[^\s,]+).*?source (?P<ip>\S+)"),
        (EDIT, r"COPY-I-FILECPY: (?P<text>.*)"),
    ),
    Platform.ARUBA_SWITCH: _rules(
        (LOGIN, r"User '(?P<user>[^']*)' logged in from (?P<ip>\S+) to (?P<via>\S+) session"),
        (LOGIN, r"\bSME (?P<via>\S+) from (?P<ip>\S+) - MANAGER"),
        (LOGOUT, r"User '(?P<user>[^']*)' logged out"),
        (EDIT, r"(?P<text>(?i:(?:startup|running)[ -]config\S* (?:has )?(?:been )?changed.*))"),
    ),
    Platform.ARUBA_CX: _rules(
        *SSHD,
        (LOGIN, r"Session (?:started|created) for user (?P<user>[^\s,]+)"),
        (LOGIN, r"User (?P<user>\S+) logged in from (?P<ip>\S+) through (?P<via>\S+)"),
        (LOGOUT, r"Session ended for user (?P<user>[^\s,]+)"),
        (LOGOUT, r"User (?P<user>\S+) logged out"),
        (EDIT, r"User (?P<user>\S+) (?P<text>(?:added|removed|changed|modified|updated) .*)"),
        (EDIT, r"(?P<text>(?i:config\S* (?:has )?(?:been )?(?:changed|saved).*))"),
    ),
    Platform.RUIJIE: _rules(
        (LOGIN, r"LOGIN_SUCCESS: (?=.*?\buser(?:name)?[ :]+(?P<user>(?!login\b)\S+))?"
                r".*?(?P<ip>\d+(?:\.\d+){3})"),
        (EDIT, r"CLI-\d-EXEC_CMD: (?P<text>.*?(?:\((?P<ip>[\d.]+)\).*)?)$"),
        (
            EDIT,
            r"SYS-\d-CONFIG_I: (?P<text>Configured from (?P<via>\S+) by (?!vty|con)(?P<user>\S+)"
            r"(?: on \S+)?(?: \((?P<ip>[^)]*)\))?)",
        ),
        (EDIT, r"SYS-\d-CONFIG_I: (?P<text>.*)"),
    ),
    Platform.LINUX: _rules(*SSHD),
}  # fmt: skip
PAIR = re.compile(r'\b(\w+)=(?:"([^"]*)"|(\S*))')
UI = re.compile(r"([\w-]+)(?:\(([^)]*)\))?")


def _fortigate(text):
    pairs = {name: quoted or plain for name, quoted, plain in PAIR.findall(text)}
    if pairs.get("type") != "event":
        return None
    way = UI.match(pairs.get("ui", ""))
    via, address = way.groups() if way else ("", "")
    who = {"user": pairs.get("user"), "via": via}
    who["address"] = _ip(address) or pairs.get("srcip", "")
    if "cfgpath" in pairs:
        parts = (pairs.get(name, "") for name in ("action", "cfgpath", "cfgobj", "cfgattr"))
        return _found(EDIT, text=" ".join(part for part in parts if part), **who)
    if pairs.get("subtype") != "system":
        return None
    if pairs.get("action") == "login" and pairs.get("status") == "success":
        return _found(LOGIN, **who)
    return _found(LOGOUT, **who) if pairs.get("action") == "logout" else None


def can_read(platform):
    return platform == Platform.FORTIGATE or platform in RULES


def read(platform, text):
    """Một dòng của loại thiết bị này. None là không phải đăng nhập, không phải sửa cấu hình."""
    if platform == Platform.FORTIGATE:
        return _fortigate(text[:4000])
    # Dòng thật của các hãng này ngắn. Dòng dài cố ý làm mẫu dò chạy rất lâu.
    text = text[:LONGEST]
    for kind, rule in RULES.get(platform, ()):
        if match := rule.search(text):
            part = match.groupdict()
            return _found(kind, part.get("user"), part.get("ip"), part.get("via"), part.get("text"))
    return None
