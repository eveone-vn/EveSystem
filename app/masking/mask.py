"""Che thông tin trước khi gửi AI (F409).

Bí mật mất hẳn, không có đường lấy lại. Tên thiết bị, IP, tên người đổi thành nhãn,
bảng đối chiếu nhãn chỉ nằm trong EveSystem, dùng để đổi câu trả lời về tên thật.
"""

import ipaddress
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from . import secrets

# Hai ký tự vùng riêng của Unicode bao quanh nhãn trong lúc xử lý, để luật sau không cắt nhầm nhãn.
OPEN, CLOSE = "\ue000", "\ue001"
LABEL = re.compile(r"\[([A-Z0-9]+-\d+)\]")
FREE = '[^\\s"\ue000\ue001]'

SECRET, NOTE, ODD = "BIMAT", "GHICHU", "CHUOILA"
# Nhãn không đổi ngược lại được.
GONE = {SECRET, NOTE, ODD}

DOMAIN_ENDINGS = (
    "com|net|org|edu|gov|info|biz|io|cloud|app|dev|vn|asia|jp|cn|sg|us|uk"
    "|local|lan|internal|corp|intranet|home|example|test"
)
# Từ hay đứng ngay sau "password", "secret" mà không phải giá trị.
NOT_VALUES = (
    "for|policy|policies|is|was|has|must|expired|expires|reset|change|changed|length|add|set|edit"
    "|print|remove|ldap|local|group|end|next|and|or|của|cho|phải|cần|đã|đổi|chưa|không|mới|cũ|nên|được"
)
# Mức chặt chỉ dùng cho AI: che cả khi không chắc.
STRICT = [
    # Ghi chú tự do trong cấu hình hay chứa mật khẩu cũ, tên người.
    (NOTE, re.compile(r"(?i)\b(?:comments?|description|alias)\s*=\s*(?P<value>\"[^\"\n]*\"|\S+)")),
    (
        NOTE,
        re.compile(
            r"(?im)^[ \t]*(?:set )?(?:comments?|description|alias|remark|location|contact)[ \t]+"
            r"(?P<value>\S[^\n]*)"
        ),
    ),
    (NOTE, re.compile(r"(?im)^[ \t]*banner \w+[ \t]+(?P<value>\S[^\n]*)")),
    (
        SECRET,
        re.compile(
            rf"(?i){secrets.BEFORE}\d?(?![\w-])\"?[ \t]*+(?:[:=]|là\b|la\b|is\b)?+[ \t]*+"
            rf"(?:(?:ENC|\d|plaintext|ciphertext)[ \t]+)?+(?!(?:{NOT_VALUES})\b)"
            rf"(?P<value>\"[^\"\n]*\"|{FREE}+)"
        ),
    ),
    # Trong cùng câu với chữ "mật khẩu" mà có từ lẫn chữ với số, hoặc dãy số dài.
    (
        SECRET,
        re.compile(
            rf"(?i){secrets.BEFORE}[^\n]{{0,60}}?(?<= )"
            rf"(?P<value>(?=\S{{0,64}}[\d@#$%^&!])(?=\S{{0,64}}[a-z]|\d{{6}}){FREE}{{5,}})"
        ),
    ),
    (SECRET, re.compile(r"(?i)\bssh-(?:rsa|ed25519|dss)\s+(?P<value>[A-Za-z0-9+/=]{16,})")),
]
UPPER = "A-ZĐÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
IDENTITY = [
    ("EMAIL", re.compile(r"(?<![\w.+-])(?P<value>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)")),
    ("DIENTHOAI", re.compile(r"(?<![\d.])(?P<value>(?:\+84|0)(?:[ .]?\d){9})(?![\d.])")),
    (
        "MAC",
        re.compile(
            r"\b(?P<value>(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}|(?:[0-9A-Fa-f]{4}\.){2}[0-9A-Fa-f]{4})\b"
        ),
    ),
    ("SERIAL", re.compile(r"\b(?P<value>F[A-Z0-9]{5,8}\d{8,10}|[A-Z]{3}\d{4}[A-Z0-9]{4})\b")),
    (
        "SERIAL",
        re.compile(
            r"(?i)\b(?:serial(?:[ -]?number)?+|s/n)\s*+[:=]?+\s*+"
            r"(?P<value>(?=[A-Z-]*\d)[A-Z0-9-]{6,})\b"
        ),
    ),
    (
        "NGUOI",
        re.compile(
            r"(?i)\b(?:(?:password|publickey) for (?:invalid user )?|username[= ]+\"?|user=\"?"
            r"|(?:snmp-server|net|system,info) user |login:\s*"
            r"|(?:failure|failed) for (?:invalid )?user |user (?=\S+ logged (?:in|out)\b)"
            r"|(?:user|ppp secret) add\b[^\n]{0,300}?\bname=\"?)"
            r"(?P<value>[^\s\"\ue000\ue001,;:]+)"
        ),
    ),
    (
        "NGUOI",
        re.compile(
            rf"\b(?i:anh|chị|cô|chú|bác|ông|bà|mr|ms|mrs)\.?[ ]+"
            rf"(?P<value>[{UPPER}]\w*(?:[ ][{UPPER}]\w*){{0,3}})"
        ),
    ),
    (
        "THIETBI",
        re.compile(
            r"(?im)^[ \t]*(?:set )?(?:hostname|sysname|switchname)\s+(?P<value>\"[^\"\n]*\"|\S+)"
        ),
    ),
    (
        "TENMIEN",
        re.compile(rf"(?i)(?<![\w.@-])(?P<value>(?:[a-z0-9-]+\.)+(?:{DOMAIN_ENDINGS}))(?![\w-])"),
    ),
]
# Mạng nội bộ. Không dùng is_private của Python vì nó gộp cả dải tài liệu, dải thử nghiệm.
INNER = [
    ipaddress.ip_network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16")
]
IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.]*\d)")
IPV6 = re.compile(r"(?<![\w:.])(?=[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:)[0-9A-Fa-f:]{3,39}(?![\w:])")
TOKEN = re.compile(r"[A-Za-z0-9+/=_$@!#%^&*.-]{20,}")


@dataclass(frozen=True)
class Masked:
    text: str
    hidden: int
    # Còn chỗ giống bí mật sau khi che thì không được gửi.
    blocked: bool


# Từ có đủ chữ, số lẫn ký hiệu, kiểu mật khẩu người hay đặt.
MIXED = re.compile(
    r"(?<![^\s\"'(,;:])(?=\S{0,40}\d)(?=\S{0,40}[A-Za-z])(?=\S{0,40}[@#$%^&!])"
    r"[^\s\"'(),;:\ue000\ue001]{5,60}"
)

# radKeyIOS9, vtyMk99: chữ thường đi trước, có cả chữ hoa lẫn số. Tên cổng, model không viết vậy.
CAMEL = re.compile(
    r"(?<![\w./@-])(?!(?i:iphone|ipad|macos|vsphere|vcenter|vmotion|esxi|pfsense|iscsi|ipsec))"
    r"(?=\w{6,40}(?![\w./@-]))(?=[A-Za-z]*\d)[a-z]+[A-Z]\w*"
)


def _bare(name):
    """Tên gõ không dấu: "Chi nhánh Hà Nội" thành "Chi nhanh Ha Noi"."""
    text = unicodedata.normalize("NFD", name).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in text if not unicodedata.combining(c))


def entropy(text):
    counts = Counter(text)
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def _is_odd(text):
    """Chuỗi dài, lộn xộn cả chữ lẫn số: thường là khoá, mã băm."""
    return entropy(text) > 3.8 and re.search(r"\d", text) and re.search(r"[A-Za-z]", text)


class Masker:
    """Giữ một bảng nhãn cho cả cuộc trò chuyện: một thiết bị luôn có đúng một nhãn.

    known: tên đã biết, dạng {"THIETBI": [...], "DIADIEM": [...], "NGUOI": [...]}.
    labels: bảng nhãn lấy lại từ lần trước, dạng {nhãn: giá trị}.
    """

    def __init__(self, known=None, labels=None):
        self.labels = dict(labels or {})
        self._by_value = {(k.split("-")[0], v.casefold()): k for k, v in self.labels.items()}
        self._count = Counter()
        for label in self.labels:
            kind, number = label.split("-")
            self._count[kind] = max(self._count[kind], int(number))
        names = [
            (name, kind)
            for kind, values in (known or {}).items()
            for name in values
            if len(name.strip()) > 1
        ]
        # Tên một chữ bỏ dấu dễ trùng từ thường ("Hà" thành "ha"), nên chỉ thêm tên từ hai chữ.
        self._names = {_bare(name).casefold(): (kind, name) for name, kind in names if " " in name}
        self._names |= {name.casefold(): (kind, "") for name, kind in names}
        # Tên dài xét trước để "SW-KHO-2" không bị cắt thành "SW-KHO".
        ordered = sorted(self._names, key=len, reverse=True)
        self._known = (
            re.compile(
                rf"(?<![\w-])(?:{'|'.join(map(re.escape, ordered))})(?![\w-])", re.IGNORECASE
            )
            if ordered
            else None
        )

    def _label(self, kind, value):
        key = (kind, value.casefold())
        if kind in GONE or key not in self._by_value:
            self._count[kind] += 1
            label = f"{kind}-{self._count[kind]}"
            if kind in GONE:
                return label
            self._by_value[key] = label
            self.labels[label] = value
        return self._by_value[key]

    def _swap_name(self, match):
        kind, name = self._names[match[0].casefold()]
        return self._tag(kind, name or match[0])

    def _tag(self, kind, value):
        return f"{OPEN}{self._label(kind, value)}{CLOSE}"

    def _apply(self, kind, rule, text):
        def swap(match):
            start, end = (at - match.start() for at in match.span("value"))
            whole = match.group(0)
            value = whole[start:end]
            if not value or OPEN in value and kind != NOTE:
                return whole
            quoted = len(value) > 1 and value[0] == value[-1] == '"'
            if quoted:
                start, end, value = start + 1, end - 1, value[1:-1]
            return whole[:start] + self._tag(kind, value) + whole[end:] if value else whole

        return rule.sub(swap, text)

    def _ipv4(self, match):
        try:
            address = ipaddress.ip_address(match[0])
        except ValueError:
            return match[0]
        if match[0].startswith(("0.", "255.")) or address.is_loopback:
            return match[0]
        if not any(address in net for net in INNER):
            return self._tag("IP", match[0])
        # Giữ số cuối để AI vẫn thấy hai máy có cùng mạng hay không.
        network, host = match[0].rsplit(".", 1)
        return f"{self._tag('MANG', network)}.{host}"

    def _ipv6(self, match):
        try:
            address = ipaddress.ip_address(match[0])
        except ValueError:
            return match[0]
        return match[0] if address.is_loopback else self._tag("IP", match[0])

    def mask(self, text):
        # Chữ giống nhãn có sẵn trong nội dung, ví dụ kẻ xấu tự viết [IP-1], không được coi là nhãn.
        text = LABEL.sub(r"(\1)", text.replace(OPEN, "").replace(CLOSE, ""))
        spans = secrets.find(text)
        out, last = [], 0
        for span in spans:
            out += [text[last : span.start], self._tag(SECRET, text[span.start : span.end])]
            last = span.end
        text = "".join([*out, text[last:]])
        for kind, rule in STRICT:
            text = self._apply(kind, rule, text)
        if self._known:
            text = self._known.sub(self._swap_name, text)
        for kind, rule in IDENTITY:
            text = self._apply(kind, rule, text)
        text = IPV6.sub(self._ipv6, IPV4.sub(self._ipv4, text))
        text = TOKEN.sub(lambda m: self._tag(ODD, m[0]) if _is_odd(m[0]) else m[0], text)
        text = MIXED.sub(lambda m: self._tag(ODD, m[0]), text)
        text = CAMEL.sub(lambda m: self._tag(ODD, m[0]), text)
        hidden = text.count(OPEN)
        left = secrets.find(re.sub(f"{OPEN}[^{CLOSE}]*{CLOSE}", "[che]", text))
        return Masked(text.replace(OPEN, "[").replace(CLOSE, "]"), hidden, bool(left))

    def reveal(self, text):
        """Đổi nhãn trong câu trả lời của AI về tên thật. Nhãn bí mật giữ nguyên."""
        return LABEL.sub(lambda m: self.labels.get(m[1], m[0]), text)
