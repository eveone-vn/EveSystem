"""Đọc tin Synology gửi tới: job nào, đạt hay lỗi.

DSM cho người dùng tự chọn dạng tin (JSON, form, chữ thường), có bản ghi sai Content-Type,
vì vậy không dựa vào tiêu đề của yêu cầu. Câu chữ là thông báo tiếng Anh của DSM.
Không chắc thì trả về "không đọc được" để người dùng xem, không đoán là đạt.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import parse_qsl

OK, PARTIAL, FAILED, UNREAD = "ok", "partial", "failed", "unread"

QUOTED = r"[\"'“‘\[]\s*(?P<name>[^\"'”’\]\n]{1,200}?)\s*[\"'”’\]]"
AFTER = r"(?:has|have|had|was|were|is|did|could|failed|completed|partially|successfully|finished)\b"
NAMES = [
    re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    for pattern in (
        r"^\W*(?:backup\s+)?(?:task|job)(?:\s+name)?\s*:\s*(?P<name>[^\n]{1,200}?)\s*$",
        rf"\b(?:task|job)\s*{QUOTED}",
        rf"{QUOTED}\s*(?:backup\s+)?(?:task|job)\b",
        rf"\b(?:task|job)\s+(?P<name>[^\n]{{1,200}}?)\s+on\s+\S+\s+{AFTER}",
        rf"\b(?:task|job)\s+(?P<name>[^\n]{{1,200}}?)\s+{AFTER}",
        rf"^\W*(?P<name>[^\n]{{1,200}}?)\s+on\s+\S+\s+{AFTER}",
    )
]
NOTHING_WRONG = re.compile(
    r"\b(?:0|no|without(?: any)?) (?:errors?|warnings?|failures?|failed)\b", re.IGNORECASE
)
# Xét theo thứ tự: "partially completed" có cả chữ completed.
STATES = [
    (PARTIAL, r"\bpartial(ly)?\b|\bwith (some )?(errors?|warnings?)\b"),
    (
        FAILED,
        r"\bfail(s|ed|ure)?\b|\berrors?\b|\bcancell?ed\b|\baborted\b|\binterrupted\b|\bunable\b"
        r"|\bunsuccessful(ly)?\b|\bnot (been )?(completed?|finished|successful)\b|\bcould not\b"
        r"|\bcannot\b|\bsuspended\b|\bmissed\b|\bstopped\b",
    ),
    (OK, r"\bcompleted?\b|\bsuccess(ful|fully)?\b|\bfinished\b"),
]
STATES = [(state, re.compile(pattern, re.IGNORECASE)) for state, pattern in STATES]
# Bắt đầu chạy, khôi phục dữ liệu không phải là kết quả của một lần backup.
OTHER = re.compile(r"\brestor(e|ed|ing|ation)\b|\b(has |been |was )?started\b", re.IGNORECASE)


@dataclass(frozen=True)
class Report:
    state: str
    job: str = ""
    text: str = ""


def _strings(value, depth=0):
    if isinstance(value, str):
        return [value]
    if depth > 5:
        return []
    if isinstance(value, dict):
        value = value.values()
    elif not isinstance(value, list):
        return []
    return [text for item in value for text in _strings(item, depth + 1)]


def _unwrap(text):
    try:
        return "\n".join(_strings(json.loads(text, strict=False)))
    except (ValueError, RecursionError):
        return None


def text_of(body):
    """Lấy phần chữ trong tin, dù tin là JSON, form hay chữ thường."""
    raw = body.decode("utf-8", errors="replace").replace("\x00", "")
    found = _unwrap(raw)
    if found is None and re.match(r"[\w.%-]+=", raw) and "\n" not in raw.strip():
        # Slack, vài dịch vụ khác đặt JSON trong ô payload của form.
        values = [value for _, value in parse_qsl(raw)]
        found = "\n".join(_unwrap(value) or value for value in values)
    text = unicodedata.normalize("NFC", raw if found is None else found)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _name(text):
    for pattern in NAMES:
        if match := pattern.search(text):
            return " ".join(match["name"].split()), match.span("name")
    return "", (0, 0)


def read(body):
    text = text_of(body)
    if not re.search(r"\b(backup|task|job)\b", text, re.IGNORECASE):
        return Report(UNREAD, text=text)
    job, (start, end) = _name(text)
    # Bỏ tên job ra trước khi xét, job tên "Error-Log" không phải là lỗi.
    rest = NOTHING_WRONG.sub(" ", f"{text[:start]} {text[end:]}")
    if not job or OTHER.search(rest):
        return Report(UNREAD, text=text)
    state = next((state for state, pattern in STATES if pattern.search(rest)), UNREAD)
    return Report(state, job if state != UNREAD else "", text)
