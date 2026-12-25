"""Tìm mật khẩu, khoá, mã truy cập trong chữ tự do hoặc trong cấu hình thiết bị.

Có hai mức. find() dùng khi lưu, khi hiện: chỉ báo chỗ đủ rõ là bí mật để không cản người viết.
RULES dùng thêm cho nội dung gửi AI, thà che thừa còn hơn sót.
"""

import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import chain, pairwise

HIDDEN = "[đã ẩn]"

# Chữ đứng trước một bí mật. Phần không dấu dành cho ghi chú gõ vội.
KEY = (
    r"(?:pass(?:word|wd|phrase|code)?|pwd|pw|psk(?:secret)?|secret|community"
    r"|(?:wpa[23]?-)?pre-?shared-key|private-key|auth-pwd|priv-pwd|api[ _-]?key|token"
    r"|key-string|passphrase|mật khẩu|mat khau|matkhau|mật mã"
    # "mat ma" không được khớp phần đầu của "mat mang", "mat may".
    r"|mat ma(?![^\W\d_])|mk"
    r"|(?:mã|ma) (?:(?:otp|mfa|2fa) )?(?:khôi phục|khoi phuc|dự phòng|du phong)"
    r"|(?:recovery|backup)[ _-](?:code|key)s?"
    # "pin" viết thường thường là cục pin.
    r"|(?-i:PIN))"
)
# Đứng riêng, đứng sau "_", "-" như db_password, hoặc dính liền như dbPassword.
BEFORE = rf"(?:(?<![^\W_]){KEY}|(?:password|passwd|secret|token|api[_-]?key))"
_KEY_WORD = re.compile(rf"(?<!\w){KEY}(?!\w)", re.IGNORECASE)
_KEY_ONLY = re.compile(KEY, re.IGNORECASE)
# "Mật khẩu WiFi khách: Hoa-Sen-88", "pass = abc123", "mk là abc123".
LABELLED = re.compile(
    rf"{BEFORE}(?:_(?:access_)?key)?\d?\b[\"']?(?P<between>[^\n:=|]{{0,40}}?)\s*(?P<sep>:=|=>|[:=]|\blà\b|\bla\b)"
    # Chỉ nhìn trước, không lấy luôn, để một dòng có hai mật khẩu vẫn tìm được cả hai.
    r"[ \t]*(?=(?P<value>\"[^\"\n]+\"|'[^'\n]+'|`[^`\n]+`|[^\n|]{1,200}))",
    re.IGNORECASE,
)
# "mk Kho@99", "mật khẩu mới Kho@100", ô bảng chép từ Excel, giá trị nằm ở dòng dưới.
LOOSE = [
    re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    for pattern in (
        rf"{BEFORE}(?:[ ]+(?:mới|cũ|moi|cu|wifi|admin|root|là|la|tạm|mặc định)){{0,3}}[ ]+"
        r"(?P<value>(?=[^\s@#$%^&!]*[@#$%^&!])[^\s,;|]{5,})",
        rf"{BEFORE}[^\n\t:=|]{{0,40}}\t+(?P<value>[^\s|]+)[ ]*(?=\t|$)",
        rf"{BEFORE}[^\n:=|]{{0,40}}[:=][ \t]*\n[ \t]*(?P<value>[^\s|]+)[ \t]*$",
        r"(?<![\w/.])(?:admin|administrator|root|sa|user|guest|ubnt)[ ]*/[ ]*"
        r"(?P<value>[^\s/,;.|]{5,})(?![/.]\w)",
        # Kiểu Kho@2025 đứng ở đâu cũng đáng ngờ: đủ chữ hoa, chữ thường, số, ký hiệu ở giữa.
        r"(?<![\w@/.:&=-])(?P<value>(?=\S{0,40}\d)"
        r"(?-i:(?=\S{0,40}[A-Z])(?=\S{0,40}[a-z]))[A-Za-z0-9]{2,30}[@#$!][A-Za-z0-9@#$!]{2,30})"
        r"(?![\w.]*\w)",
    )
]
# Cú pháp cấu hình của từng hãng, nhóm value là phần bí mật.
CONFIG = [
    re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    for pattern in (
        r"(?s:-----BEGIN [A-Z ]*PRIVATE KEY-----(?P<value>.*?)"
        r"(?:-----END [A-Z ]*PRIVATE KEY-----|\Z))",
        r"(?<=://)[^/\s:@]*:(?P<value>[^/\s]+)(?=@[^/\s@])",
        r"\bauthorization:\s*\w+\s+(?P<value>\S+)",
        # FortiGate
        r"^[ \t]*set [\w-]{0,40}?(?:passw(?:or)?d|psksecret|passphrase|secret|-pwd|private-key"
        r"|(?:api|ddns|auth(?:entication)?|md5|enc(?:ryption)?|shared)-key|(?<=set )key)\d?"
        r"[ \t]+(?:ENC[ \t]+)?(?P<value>\"[^\"\n]*\"|\S+)",
        r"config system snmp community\s+edit \S+\s+set name (?P<value>\"[^\"\n]*\"|\S+)",
        # MikroTik
        r"\b(?:password|secret|private-key|preshared-key|wpa[23]?-pre-shared-key|passphrase"
        r"|(?:tcp-md5|auth(?:entication)?)-key|auth(?:entication)?-password|encryption-password)=(?P<value>\"[^\"\n]*\"|[^\s\"]+)",
        r"/?snmp[ /]community\b[^\n]{0,300}?\bname=(?P<value>\"[^\"\n]*\"|\S+)",
        # Cisco, Ruijie, Aruba
        r"^[ \t]*enable (?:algorithm-type \S+ )?"
        r"(?:password|secret)\s+(?:\d{1,2}\s+)?(?P<value>\S+)",
        r"\busername\s+\S+\s+(?:privilege\s+\d+\s+)?(?:algorithm-type \S+ )?"
        r"(?:password|secret)\s+(?:(?:\d{1,2}|plaintext|ciphertext)\s+)?(?P<value>\S+)",
        r"^[ \t]*password\s+(?:(?:\d{1,2}|plaintext|ciphertext)\s+)?(?P<value>\S+)\s*$",
        r"\bsnmp-server community\s+(?:\d\s+)?(?P<value>\"[^\"\n]*\"|\S+)",
        r"\bsnmp-server host\s+\S+\s+(?:(?:traps|informs)\s+)?version\s+(?:1|2c)\s+(?P<value>\S+)",
        r"\bsnmp-server user\b[^\n]{0,300}?\bauth\s+(?:md5|sha\S*)\s+(?P<value>\S+)",
        r"\bsnmp-server user\b[^\n]{0,300}?\bpriv\s+(?:3?des|aes)(?:\s+\d+)?\s+(?P<value>\S+)",
        r"\bsnmpv3 user\b[^\n]{0,300}?\bauth\s+(?:md5|sha\S*)\s+(?:(?:plain|cipher)text\s+)?"
        r"(?P<value>\"[^\"\n]*\"|\S+)",
        r"\bsnmpv3 user\b[^\n]{0,300}?\bpriv\s+(?:3?des|aes\S*)\s+(?:(?:plain|cipher)text\s+)?"
        r"(?P<value>\"[^\"\n]*\"|\S+)",
        r"\bneighbor\s+\S+\s+password\s+(?:(?:\d|plaintext|ciphertext)\s+)?(?P<value>\S+)",
        r"\bpassword\s+(?:manager|operator)\b[^\n]{0,100}?\b(?:plaintext|sha1|sha256|sha-256)\s+"
        r"(?P<value>\"[^\"\n]*\"|\S+)",
        r"\bisakmp key\s+(?:\d\s+)?(?P<value>\S+)",
        r"\bpre-shared-key\s+(?:(?:local|remote)\s+)?"
        r"(?:(?:\d|ascii-text|hexadecimal|plaintext|ciphertext)\s+)?(?P<value>\"[^\"\n]*\"|[^\s=\"]\S*)",
        r"\b(?:tacacs|radius)(?:-server)?\b[^\n]{0,300}?\bkey\s+"
        r"(?:(?:\d|plaintext|ciphertext)\s+)?(?P<value>\S+)",
        r"\bwpa-psk\s+(?:ascii|hex)\s+(?:\d\s+)?(?P<value>\S+)",
        r"\bwpa-passphrase\s+(?P<value>\S+)",
        r"\bkey-string\s+(?:\d\s+)?(?P<value>\S+)",
        r"\b(?:password|secret|key)\s+(?:[0579]|plaintext|ciphertext|simple|(?:irreversible-)?cipher)\s+"
        r"(?P<value>\"[^\"\n]*\"|[!-~]{4,}(?!\S))",
        r"\b(?:message-digest|authentication)-key\s+\d+\s+\w+\s+(?:\d\s+)?(?P<value>\S+)",
        r"\bcommunity\s+(?:read|write)\s+(?:(?:cipher|simple)\s+)?(?P<value>\S+)",
        r"\bpre-shared-key\s+address\b[^\n]{0,100}?\bkey\s+(?:\d\s+)?(?P<value>\S+)",
        # Khối "radius server NPS", khoá nằm một mình một dòng.
        r"^[ \t]+key\s+(?:\d\s+)?(?P<value>(?=\S*[A-Za-z])\S{4,})[ \t]*$",
        r"\bpassword\s+(?:\d\s+)?(?P<value>(?=\S*\d)(?=\S*[A-Za-z])[!-~]{5,})[ \t]*$",
        r"\bnhrp authentication\s+(?P<value>\S+)",
        r"\b(?:standby|vrrp)\s+\d+\s+authentication\s+(?:text\s+)?(?!md5\b|text\b|mode\b)"
        r"(?P<value>\S+)",
        r"\bmgmt-user\s+\S+\s+(?:\S+\s+){0,2}(?P<value>[0-9a-f]{16,})",
        r"\bsecret-encrypt\s+(?P<value>\S+)",
        r"\bset-key\s+(?:ascii|hex)\s+(?:\d\s+)?(?P<value>\S+)",
        r"\bbearer\s+(?P<value>[\w.~+/=-]{8,})",
        r"\bENC\s+(?P<value>[A-Za-z0-9+/=]{12,})",
        # Lệnh hay dán vào ghi chú
        r"\bnet user\s+\S+\s+(?!/)(?P<value>\S+)",
        r"\bmysql\w*\b[^\n]{0,300}?\s-p(?P<value>[^\s-]\S*)",
        r"\bcurl\b[^\n]{0,300}?\s(?:-u|--user)[ =]?[\"']?[^\s:]+:(?P<value>[^\s\"']+)",
        r"\bsnmp\w+[ ][^\n]{0,300}?-c[ ]*(?P<value>[^\s-]\S*)",
        r"\bsnmp\w+[ ][^\n]{0,300}?-A[ ]*(?P<value>[^\s-]\S*)",
        r"\bsnmp\w+[ ][^\n]{0,300}?-X[ ]*(?P<value>[^\s-]\S*)",
        r"\b(?:requirepass|masterauth)\s+(?P<value>\S+)",
        r"\s-U\s+[^\s%]+%(?P<value>\S+)",
        r"(?<![\w.-])[\w.-]{1,40}:(?P<value>[^\s:\"']{1,60})[\"']?[ ]{0,5}"
        r"\|\s*(?:sudo\s+)?chpasswd\b",
        r"\b(?:plink|pscp|psftp|putty)\b[^\n]{0,300}?\s-pw\s+(?P<value>\S+)",
        r"\b(?:docker|podman|registry) login\b[^\n]{0,300}?\s(?:-p|--password)[ =](?P<value>\S+)",
        r"\s--communities[ =](?P<value>\S+)",
        r"\bsshpass\s+-p\s*(?P<value>\"[^\"\n]*\"|'[^'\n]*'|\S+)",
        r"\bConvertTo-SecureString\s+(?:-String\s+)?(?P<value>\"[^\"\n]*\"|'[^'\n]*'|[^\s-]\S*)",
    )
]
# Mã truy cập tự nhận ra được bằng phần đầu hoặc hình dạng.
KNOWN = re.compile(
    r"(?P<value>"
    r"\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_\w{30,}|\bglpat-[\w-]{20,}"
    r"|\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{35}"
    r"|\bxox[abprs]-[\w-]{10,}|\bhv[sbr]\.[\w-]{20,}"
    r"|\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*"
    r"|(?<!\d)\d{8,10}:AA[\w-]{30,}"
    r"|\b(?:[A-Z0-9]{5}-){4}[A-Z0-9]{5}\b"
    # Khoá khôi phục BitLocker.
    r"|\b(?:\d{6}-){7}\d{6}\b"
    r"|\$(?:1|5|6|8|9|14|1a|2[aby]|y)\$[^\s\"']{8,}"
    r")"
)
# File export của RouterOS: tên của từng community nằm ở các dòng dưới dòng mở mục.
_COMMUNITIES = re.compile(r"^/snmp[ /]community\b.*(?:\n(?!/).*)*", re.MULTILINE)
_NAME = re.compile(r"\bname=(?P<value>\"[^\"\n]*\"|[^\s\"]+)")
WRAP = re.compile(r"\\\r?\n[ \t]*")
_DATE = re.compile(r"\d{1,4}([/.-])\d{1,2}\1\d{1,4}\Z")
_KEEPER = re.compile(r"người[^\n]{0,20}\Z", re.IGNORECASE)
_APP_PASSWORD = re.compile(r"[a-z]{4}(?: [a-z]{4}){3}")
_MASKED = re.compile(r"[*•●xX.…_-]{3,}\Z|\[|<|\(")
# Từ hay điền sau dấu hai chấm mà không phải mật khẩu.
_WORDS = re.compile(
    r"(?:required|optional|true|false|none|null|yes|no|enabled?|disabled?|unchanged|default|empty"
    r"|openbao|keepass\w*|bitwarden|1password|vault|excel|word)\Z",
    re.IGNORECASE,
)
_CELL_RULE = re.compile(r"\s*:?-{3,}:?\s*")


@dataclass(frozen=True)
class Secret:
    start: int
    end: int
    line: int


def _looks_secret(value, alone, quoted):
    """Phân biệt "Mật khẩu: Hoa-Sen-88" với "Mật khẩu: đổi 90 ngày một lần"."""
    value = value.rstrip(".,;")
    if len(value) < 4 or _MASKED.match(value) or _WORDS.match(value) or _DATE.match(value):
        return False
    if re.match(r"https?://", value, re.IGNORECASE):
        return False
    if quoted:
        return True
    if any(c.isdigit() for c in value) and any(c.isalpha() for c in value):
        return True
    if value.isdigit():
        return alone or len(value) >= 6
    if re.search(r"[@#$%^&*!~+=\\]", value):
        return True
    if not value.isascii():
        return False
    # Chữ hoa nằm giữa từ, ví dụ matKhauMoi, HoaSen. Viết tắt toàn chữ hoa thì không tính.
    # congty_ro cũng vậy, chữ viết thường ngày không có dấu gạch dưới.
    if re.search(r"[a-z][A-Z]|\w_\w", value):
        return True
    return alone


def _phrase(value):
    """Cụm từ có số, từ nào cũng viết hoa: "Hoa Sen 88"."""
    words = value.split()
    return _APP_PASSWORD.fullmatch(value) or (
        2 <= len(words) <= 6
        and any(w.isdigit() for w in words)
        and all(w.isdigit() or w[0].isupper() for w in words)
    )


def _labelled(text):
    for match in LABELLED.finditer(text):
        raw = match["value"]
        start = match.start("value")
        if raw[0] in "\"'`" and raw[-1] == raw[0] and len(raw) > 2:
            if _looks_secret(raw[1:-1], True, True):
                yield start + 1, start + len(raw) - 1
            continue
        value = raw.rstrip()
        first = value.split()[0] if value.split() else ""
        # "Người giữ mật khẩu: Trung" là tên người.
        named = _KEEPER.search(text, max(0, match.start() - 30), match.start())
        alone = first == value and not named
        # "là" hay gặp trong câu thường nên chỉ tin khi giá trị có số hoặc ký tự đặc biệt.
        if _looks_secret(first, alone and match["sep"].lower() not in ("là", "la"), False):
            first = first.rstrip(".,;\"'")
            yield start, start + len(first)
        elif _phrase(value):
            yield start, start + len(value)


def _loose(text):
    for rule in LOOSE:
        for match in rule.finditer(text):
            if _looks_secret(match["value"], False, False):
                yield match.span("value")


def _table_cells(text):
    """Cột có tiêu đề là mật khẩu trong bảng Markdown, bảng chép từ Excel."""
    columns, offset = None, 0
    for line in text.splitlines(keepends=True):
        if "|" not in line:
            columns = None
        else:
            cells, at = [], offset
            for cell in line.rstrip("\r\n").split("|"):
                cells.append((at, cell))
                at += len(cell) + 1
            keys = {
                i for i, (_, cell) in enumerate(cells) if len(cell) < 60 and _KEY_WORD.search(cell)
            }
            # Bảng đọc theo hàng: "| Mật khẩu | HoaSen99 |".
            for i in keys:
                if i + 1 < len(cells) and _looks_secret(cells[i + 1][1].strip(), False, False):
                    value = cells[i + 1][1].strip()
                    start = cells[i + 1][0] + cells[i + 1][1].index(value)
                    yield start, start + len(value)
            if columns is None:
                columns = keys
            else:
                for i in columns:
                    if i >= len(cells) or _CELL_RULE.fullmatch(cells[i][1]):
                        continue
                    value = cells[i][1].strip()
                    if _looks_secret(value, " " not in value, False):
                        start = cells[i][0] + cells[i][1].index(value)
                        yield start, start + len(value)
        offset += len(line)


def _config(text):
    names = (_NAME.finditer(text, part.start(), part.end()) for part in _COMMUNITIES.finditer(text))
    for found in chain((rule.finditer(text) for rule in (*CONFIG, KNOWN)), names):
        for match in found:
            start, end = match.span("value")
            if text[start:end].startswith('"') and end - start > 1:
                start, end = start + 1, end - (text[end - 1] == '"')
            value = text[start:end]
            # "password policy", "set password-policy enable" không phải bí mật.
            if (
                value.strip("\\")
                and not (_MASKED.match(value) or _WORDS.match(value))
                and not _KEY_ONLY.fullmatch(value)
            ):
                yield start, end


def merge(spans):
    """Gộp các đoạn chồng lên nhau, xếp theo thứ tự."""
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        elif end > start:
            merged.append([start, end])
    return [tuple(span) for span in merged]


def _spans(text):
    yield from _config(text)
    yield from _labelled(text)
    yield from _loose(text)
    yield from _table_cells(text)


def _wrapped(text):
    """RouterOS, shell ngắt dòng dài bằng dấu \\, có khi ngay sau password= hoặc giữa mật khẩu.

    Tìm trên bản đã nối dòng rồi đổi về vị trí cũ. Chỗ ngắt nằm giữa bí mật thì tách làm hai đoạn
    để số dòng không đổi.
    """
    breaks = list(WRAP.finditer(text))
    if not breaks:
        return
    places, ends, removed = [], [], 0
    for found in breaks:
        places.append(found.start() - removed)
        ends.append(found.end())
        removed += found.end() - found.start()
    for start, end in _spans(WRAP.sub("", text)):
        inside = places[bisect_right(places, start) : bisect_left(places, end)]
        cuts = [start, *dict.fromkeys(inside), end]
        for left, right in pairwise(cuts):
            before = bisect_right(places, left)
            at = left + (ends[before - 1] - places[before - 1] if before else 0)
            yield at, at + right - left


def find(text):
    spans = merge([*_spans(text), *_wrapped(text)])
    found, line, last = [], 1, 0
    for start, end in spans:
        line += text.count("\n", last, start)
        found.append(Secret(start, end, line))
        last = start
    return found


def redact(text):
    """Thay mọi bí mật tìm được bằng [đã ẩn]."""
    out, last = [], 0
    for secret in find(text):
        out += [text[last : secret.start], HIDDEN]
        last = secret.end
    return "".join([*out, text[last:]]) if last else text
