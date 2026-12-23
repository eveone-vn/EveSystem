"""Tìm không dấu, tìm theo từ cùng nghĩa, cắt đoạn trích."""

import re
import unicodedata

# Gõ từ nào trong nhóm cũng ra trang có từ kia. Viết không dấu, chữ thường.
SAME = [
    ("wifi", "wi-fi", "khong day", "wireless"),
    ("tuong lua", "firewall"),
    ("bo chuyen mach", "switch"),
    ("bo dinh tuyen", "router"),
    ("may chu", "server"),
    ("may in", "printer"),
    ("sao luu", "backup"),
    ("khoi phuc", "restore"),
    ("bo luu dien", "ups"),
    ("mang rieng ao", "vpn"),
    ("tai khoan", "account", "user"),
    ("mat khau", "password"),
    ("so do", "diagram", "topology"),
    ("cau hinh", "config"),
    ("chung chi", "ssl", "certificate"),
    ("ban quyen", "license"),
    ("ten mien", "domain"),
    ("luu tru", "nas", "storage"),
]
_ANY = [(re.compile(rf"(?<!\w)(?:{'|'.join(group)})(?!\w)"), group) for group in SAME]


def _plain(char):
    if char in "đĐ":
        return "d"
    return (unicodedata.normalize("NFD", char)[0].lower() or char)[0]


def fold(text):
    """Bỏ dấu, đổi về chữ thường. Độ dài giữ nguyên để dò ngược vị trí trong bản gốc."""
    return "".join(map(_plain, text))


def key(text):
    """Chữ để lập chỉ mục: bản không dấu, thêm các từ cùng nghĩa ở cuối."""
    plain = fold(text)
    more = [" ".join(group) for rule, group in _ANY if rule.search(plain)]
    return "\n".join([plain, *more])


def split(text, limit=8):
    words = (word.strip(".,;:!?\"'()[]") for word in fold(text).split())
    return [word for word in dict.fromkeys(words) if word][:limit]


# Dấu của Markdown, của bảng: đọc trong đoạn trích chỉ thấy rối.
_MARKS = re.compile(
    r"^[ \t]*(?:#+|>|[-*+])[ \t]+|\[\[|\]\]|\*\*|`"
    r"|\|?(?:[ \t]*:?-{3,}:?[ \t]*\|)+|[ \t]*\|[ \t]*",
    re.MULTILINE,
)


def tidy(text):
    return _MARKS.sub(lambda m: " " if "|" in m[0] else "", text)


def snippet(text, words, around=90):
    """Đoạn quanh từ tìm thấy đầu tiên, dạng [(chữ, có tô đậm không), ...]."""
    plain = fold(text)
    rule = (
        re.compile("|".join(map(re.escape, sorted(words, key=len, reverse=True))))
        if words
        else None
    )
    first = rule.search(plain) if rule else None
    start = max(0, first.start() - around) if first else 0
    end = min(len(text), (first.end() if first else 0) + 2 * around)
    # Không cắt giữa từ.
    while start and not text[start - 1].isspace() and start > (first.start() - around - 20):
        start -= 1
    while end < len(text) and not text[end].isspace() and end < start + 4 * around:
        end += 1
    parts, last = [("…", False)] if start else [], start
    for match in rule.finditer(plain, start, end) if rule else ():
        parts += [
            (text[last : match.start()], False),
            (match[0] and text[slice(*match.span())], True),
        ]
        last = match.end()
    parts.append((text[last:end] + ("…" if end < len(text) else ""), False))
    return [part for part in parts if part[0]]
