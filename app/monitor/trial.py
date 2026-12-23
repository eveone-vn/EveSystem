"""Nút Thử kết nối: hỏi thiết bị một lần, chỉ đọc, không thay đổi gì."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import urlopen

from .snmp import ping_url, snmp_url

PING_WAIT = 8
SNMP_WAIT = 25
VALUE = re.compile(r"^(\w+)(?:\{([^}]*)\})? (\S+)$", re.MULTILINE)
SYSTEM = ("system",)


@dataclass(frozen=True)
class Line:
    level: str
    title: str
    detail: str = ""


@dataclass(frozen=True)
class Result:
    ok: bool
    title: str
    lines: list


class NotReady(Exception):
    """Bộ đọc số liệu của EveSystem chưa chạy, không phải lỗi của thiết bị."""


def _fetch(url, wait):
    try:
        with urlopen(url, timeout=wait) as answer:  # noqa: S310 (địa chỉ cố định trong cấu hình)
            return 200, answer.read().decode()
    except HTTPError as error:
        return error.code, error.read().decode(errors="replace")
    except TimeoutError:
        return 500, "timeout"
    except (OSError, HTTPException) as error:
        raise NotReady from error


def ping(address):
    """Số mili giây, None là không trả lời."""
    _, body = _fetch(ping_url(address), PING_WAIT)
    values = {(name, labels): float(value) for name, labels, value in VALUE.findall(body)}
    if values.get(("probe_success", "")) != 1:
        return None
    return values.get(("probe_icmp_duration_seconds", 'phase="rtt"'), 0) * 1000


def _snmp_error(body, account):
    """Đổi lỗi kỹ thuật của snmp_exporter thành điều cần sửa."""
    text = body.lower()
    name = account.name
    if "unknown auth" in text:
        return Line("wait", "Bộ mật khẩu vừa lưu", "Chờ 15 giây rồi bấm Thử kết nối lần nữa")
    if "unknown user" in text:
        return Line("bad", "Đăng nhập SNMPv3", f"Thiết bị không có tên người dùng của bộ {name}")
    if any(word in text for word in ("digest", "authentic", "decrypt", "security level")):
        reason = f"Tên người dùng, mật khẩu hoặc thuật toán xác thực của bộ {name} chưa khớp"
        return Line("bad", "Đăng nhập SNMPv3", reason)
    if "timeout" in text or "deadline" in text or "refused" in text:
        reason = "Thiết bị chưa bật SNMP hoặc chưa cho phép IP của EveSystem"
        # Sai những thứ này thì thiết bị im lặng, không báo lỗi.
        reason += ". Cũng có thể sai "
        reason += "mật khẩu, thuật toán mã hoá" if account.is_v3 else "community"
        return Line("bad", "SNMP không trả lời", reason)
    return Line("bad", "Đọc SNMP", "Thiết bị trả lời không đúng dạng SNMP")


def snmp(address, account):
    status, body = _fetch(snmp_url(address, account, SYSTEM), SNMP_WAIT)
    title = f"Đăng nhập {account.get_version_display()}"
    if status == 200 and "sysUpTime" in body:
        return [Line("ok", title, "Đúng mật khẩu, đọc được số liệu")]
    return [_snmp_error(body, account)]


def run(address, account=None):
    try:
        # Hỏi cùng lúc để không phải chờ lần lượt.
        with ThreadPoolExecutor(2) as pool:
            reach = pool.submit(ping, address)
            read = pool.submit(snmp, address, account) if account else None
            took = reach.result()
            lines = read.result() if read else []
    except NotReady:
        line = Line("wait", "Bộ đọc số liệu chưa chạy", "Chờ 1 phút rồi thử lại")
        return Result(False, "Chưa thử được, lỗi nằm ở EveSystem.", [line])
    if took is not None:
        detail = f"Trả lời sau {took:.0f} ms" if took >= 1 else "Trả lời dưới 1 ms"
        lines.insert(0, Line("ok", "Kết nối", detail))
    elif lines and lines[0].level == "ok":
        fix = "Thiết bị không trả lời ping. Cho phép ping từ IP của EveSystem"
        lines.insert(0, Line("bad", "Kết nối", fix))
    else:
        fix = "Không trả lời ping. Kiểm tra IP quản trị, dây mạng, VPN, quy tắc chặn ping"
        lines = [Line("bad", "Kết nối", fix)]
    ok = all(line.level == "ok" for line in lines)
    if ok:
        title = "Thử đạt, đọc được số liệu." if account else "Thử đạt, thiết bị trả lời."
    elif took is not None:
        title = "Thiết bị còn kết nối, chưa đọc được số liệu."
    else:
        title = "Chưa kết nối được thiết bị."
    return Result(ok, title, lines)
