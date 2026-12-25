"""Hỏi kho nhật ký (VictoriaLogs). Người dùng chỉ đưa chữ cần tìm, câu truy vấn viết sẵn ở đây."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings

from access import scope
from inventory.models import Device
from ipam.models import IpAddress

SECONDS = 10
MOST_WORDS = 8
# Kho chia khoảng theo giờ UTC, lệch đi để khoảng 12 giờ bắt đầu đúng 0 giờ Việt Nam.
OFFSET = "7h"
# Giờ của kho có tới phần tỷ giây, giữ nguyên chữ để xem tiếp trang sau không sót, không lặp dòng.
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z", re.ASCII)
WORD = re.compile(r'(-?)(?:"([^"]+)"|(\S+))')

# Mức theo chuẩn syslog. FortiGate, MikroTik ghi mức trong nội dung, phần đầu của dòng thường để
# chung một mức nên phải xem cả hai.
LEVELS = {
    "loi": ("Lỗi trở lên", "0,1,2,3", "emergency|alert|critical|error"),
    "canh-bao": ("Cảnh báo trở lên", "0,1,2,3,4", "emergency|alert|critical|error|warning"),
}
# Xếp đúng số mức của syslog.
NAMES = ("emergency", "alert", "critical", "error", "warning", "notice", "info", "debug")
FORTI = re.compile(r'\blevel="?([a-z]+)')
# Đăng nhập sai: MikroTik, FortiGate, Cisco IOS, Ruijie, Cisco SB, Aruba, máy chạy OpenSSH.
WRONG = "|".join(
    (
        r"login failure for user ",
        r'\baction="login" (?:.* )?status="failed"',
        r"LOGIN_FAIL",
        r"AAA-W-REJECT",
        r"Invalid user name/password",
        r"Failed (?:password|publickey) for ",
    )
)
TOPICS = re.compile(r"[a-z0-9-]+(?:,[a-z0-9-]+)+(?= )", re.ASCII)


class StoreDown(Exception):
    """Không hỏi được kho nhật ký."""


class TooWide(Exception):
    """Kho không tìm xong trong thời gian cho phép."""


def _quote(text):
    return json.dumps(text, ensure_ascii=False)


def _words(text):
    """Phải có đủ các từ, không phân biệt hoa thường, gõ nửa đầu cũng ra. Dấu trừ là loại bỏ."""
    parts = []
    for minus, phrase, word in WORD.findall(text):
        found = phrase or word
        if any(letter.isalnum() for letter in found):
            quoted = _quote(found)
            one = f"(i({quoted}*) or app_name:i({quoted}*))"
            parts.append(f"!{one}" if minus else one)
    return parts[:MOST_WORDS]


def _level(key):
    if key not in LEVELS:
        return []
    _, numbers, names = LEVELS[key]
    topics = f"^[a-z0-9,-]*({names})"
    return [
        f"(severity:in({numbers}) or _msg:~{_quote(f' level="?({names})')}"
        f" or _msg:~{_quote(topics)} or app_name:~{_quote(topics)})"
    ]


def visible_addresses():
    """Địa chỉ của các thiết bị người đang xem được thấy, None là không giới hạn."""

    def read():
        yield from Device.objects.exclude(mgmt_ip=None).values_list("mgmt_ip", flat=True)
        yield from IpAddress.objects.exclude(device=None).values_list("address", flat=True)

    return scope.visible("dia-chi", read)


@dataclass(frozen=True)
class Look:
    """Điều kiện tìm. start, end là chữ khớp STAMP. addresses None là mọi địa chỉ."""

    start: str
    end: str
    text: str = ""
    level: str = ""
    addresses: tuple | None = None

    @property
    def query(self):
        parts, addresses = [f"_time:[{self.start}, {self.end})"], self.addresses
        seen = visible_addresses()
        if seen is not None:
            # Người chỉ thấy vài chi nhánh. Danh sách rỗng thì không khớp dòng nào.
            chosen = seen if addresses is None else seen & set(addresses)
            addresses = sorted(chosen) or ("",)
        if addresses is not None:
            parts.append(f"remote_ip:in({','.join(map(_quote, addresses))})")
        return " ".join([*parts, *_level(self.level), *_words(self.text)])


@dataclass(frozen=True)
class Line:
    stamp: str
    at: datetime
    address: str
    text: str
    app: str = ""
    host: str = ""
    severity: int | None = None

    @property
    def whole(self):
        """Kèm phần đầu %SYS-5-CONFIG_I mà kho đã tách ra."""
        return f"{self.app}: {self.text}" if self.app.startswith("%") else self.text


def stamp(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _time(text):
    head, _, part = text.rstrip("Z").partition(".")
    return datetime.fromisoformat(f"{head}.{part[:6]:0<6}+00:00")


def _ask(query, limit):
    url = f"{settings.LOGS_URL}/select/logsql/query"
    data = urlencode({"query": query, "limit": limit, "timeout": f"{SECONDS - 1}s"}).encode()
    try:
        with urlopen(url, data, timeout=SECONDS) as answer:  # noqa: S310 (địa chỉ cố định)
            return [json.loads(row) for row in answer if row.strip()]
    except HTTPError as error:
        raise (TooWide if error.code in (422, 429, 503) else StoreDown) from None
    except TimeoutError:
        raise TooWide from None
    except (OSError, HTTPException, ValueError):
        raise StoreDown from None


def _severity(row):
    """Mức ghi trong nội dung (FortiGate, MikroTik) đúng hơn mức ở đầu dòng syslog."""
    text = row.get("_msg", "")
    topics = TOPICS.match(text)
    said = topics[0].split(",") if topics else FORTI.findall(text)[:1]
    known = [NAMES.index(name) for name in said if name in NAMES]
    if known:
        return min(known)
    head = row.get("severity", "")
    return int(head) if head.isdecimal() and int(head) < len(NAMES) else None


def _line(row):
    return Line(
        stamp=row["_time"],
        at=_time(row["_time"]),
        address=row.get("remote_ip", ""),
        text=row.get("_msg", ""),
        app=row.get("app_name", ""),
        host=row.get("hostname", ""),
        severity=_severity(row),
    )


def lines(look, limit):
    """Các dòng mới nhất khớp điều kiện, mới trước cũ sau."""
    rows = _ask(f"{look.query} | sort by (_time desc) limit {limit}", limit)
    return [_line(row) for row in rows]


def follow(look, pattern, limit):
    """Các dòng khớp mẫu viết sẵn trong code, cũ trước mới sau, để đọc tiếp từ chỗ đang dở."""
    query = f"{look.query} {_matches(pattern)} | sort by (_time) limit {limit}"
    return [_line(row) for row in _ask(query, limit)]


def _matches(pattern):
    """Dòng đúng RFC 3164 của Cisco có phần %SYS-5-CONFIG_I nằm ở app_name, không ở nội dung."""
    quoted = _quote(pattern)
    return f"(_msg:~{quoted} or app_name:~{quoted})"


def failures(look):
    """Mỗi địa chỉ báo bao nhiêu lần đăng nhập sai: [(địa chỉ, số lần)]."""
    query = f"{look.query} {_matches(WRONG)} | stats by (remote_ip) count() so"
    return [(row["remote_ip"], int(row["so"])) for row in _ask(query, 1000)]


def count(look):
    (row,) = _ask(f"{look.query} | stats count() so", 1) or [{}]
    return int(row.get("so", 0))


def sources(start, end):
    """Địa chỉ đang gửi: {địa chỉ: (số dòng, lần cuối)}."""
    rows = _ask(f"_time:[{start}, {end}) | stats by (remote_ip) count() so, max(_time) cuoi", 5000)
    seen = visible_addresses()
    return {
        row["remote_ip"]: (int(row["so"]), _time(row["cuoi"]))
        for row in rows
        if seen is None or row["remote_ip"] in seen
    }


def per_hour(look):
    """Số dòng trong từng giờ: {giờ bắt đầu: số dòng}. Giờ không có dòng nào thì không có mặt."""
    rows = _ask(f"{look.query} | stats by (_time:1h) count() so", 1000)
    return {_time(row["_time"]): int(row["so"]) for row in rows}


def over_time(look, minutes):
    """Số dòng theo từng khoảng: {lúc bắt đầu: (số dòng, số dòng từ mức cảnh báo)}."""
    (bad,) = _level("canh-bao")
    rows = _ask(
        f"{look.query} | stats by (_time:{minutes}m offset {OFFSET}) "
        f"count() so, count() if ({bad}) xau",
        1000,
    )
    return {_time(row["_time"]): (int(row["so"]), int(row["xau"])) for row in rows}


def loudest(look, limit):
    """Địa chỉ gửi nhiều dòng nhất: [(địa chỉ, số dòng)]."""
    query = f"{look.query} | stats by (remote_ip) count() so | sort by (so desc) limit {limit}"
    return [(row["remote_ip"], int(row["so"])) for row in _ask(query, limit)]


def talkers(look, limit=1000):
    """[(IP nguồn, IP đích, số byte hai chiều)], nhiều trước, theo nhật ký kết nối của FortiGate.

    Kết nối kéo dài thì cứ 2 phút FortiGate ghi thêm một dòng, sentdelta, rcvddelta là phần mới.
    Dòng lúc đóng của kết nối đó ghi tổng từ đầu nên bỏ qua để không cộng hai lần.
    """
    query = (
        f'{look.query} _msg:~" srcip=" | unpack_logfmt fields '
        "(srcip, dstip, sentbyte, rcvdbyte, sentdelta, rcvddelta, duration)"
        " | stats by (srcip, dstip) sum(sentdelta, rcvddelta) dai,"
        ' sum(sentbyte, rcvdbyte) if (sentdelta:"" duration:<=120) ngan'
        " | math (dai default 0) + (ngan default 0) as tong"
        f" | sort by (tong desc) limit {limit} | fields srcip, dstip, tong"
    )
    return [
        (row["srcip"], row["dstip"], float(row["tong"]))
        for row in _ask(query, limit)
        if row.get("srcip") and row.get("dstip")
    ]
