"""Nút Thử kết nối: hỏi thiết bị một lần, chỉ đọc, không thay đổi gì."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import urlopen

from . import agent, profiles
from .snmp import agent_url, ping_url, snmp_url

PING_WAIT = 8
SNMP_WAIT = 25
AGENT_WAIT = 12
ERROR = re.compile(r'err="((?:[^"\\]|\\.)*)"')
VALUE = re.compile(r"^(\w+)(?:\{([^}]*)\})? (\S+)$", re.MULTILINE)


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


def _named(body, name):
    """Chữ nằm trong nhãn, ví dụ fgSysVersion{fgSysVersion="v7.4.8"} 1, hoặc con số."""
    for found, labels, value in VALUE.findall(body):
        if found == name:
            return labels.partition('"')[2].rpartition('"')[0] if f'{name}="' in labels else value
    return None


def snmp(address, account, profile):
    module, sign = profiles.SIGN.get(profile, ("system", "sysUpTime"))
    modules = dict.fromkeys(("system", module))
    status, body = _fetch(snmp_url(address, account, modules), SNMP_WAIT)
    title = f"Đăng nhập {account.get_version_display()}"
    if status != 200 or not (_named(body, "sysUpTime") or _named(body, sign)):
        return [_snmp_error(body, account)]
    lines = [Line("ok", title, "Đúng mật khẩu, đọc được số liệu")]
    if profile in profiles.SIGN:
        label = profiles.Profile(profile).label
        found = _named(body, sign)
        if found is None:
            fix = f"Không thấy số liệu của {label}. Kiểm tra ô Loại thiết bị"
            lines.append(Line("bad", f"Số liệu {label}", fix))
        elif sign.lower().endswith("version"):
            lines.append(Line("ok", f"Số liệu {label}", f"Phiên bản {found}"))
        else:
            lines.append(Line("ok", f"Số liệu {label}", "Đọc được CPU"))
    return lines


def errors_in(body):
    """Các lỗi trong phần debug của blackbox_exporter. Phần còn lại có sẵn chữ timeout, lookup."""
    return " ".join(ERROR.findall(body) if "msg=" in body else [body]).lower()


def _agent_error(body):
    text = errors_in(body)
    if "refused" in text:
        return "Agent chưa cài hoặc dịch vụ windows_exporter đang dừng"
    if "certificate is valid for" in text:
        return "Chứng chỉ của agent thuộc IP khác. Tải lại bộ cài, chạy lại trên máy chủ"
    if "unknown authority" in text or "certificate required" in text or "bad certificate" in text:
        return "Chứng chỉ của agent không khớp. Tải lại bộ cài, chạy lại trên máy chủ"
    if "expired" in text or "not yet valid" in text:
        return "Chứng chỉ của agent hết hạn hoặc sai giờ. Kiểm tra ngày giờ trên máy chủ"
    if "server gave http response" in text or "first record does not look like" in text:
        return "Agent đang chạy không có chứng chỉ. Chạy lại cai-dat.ps1 trên máy chủ"
    if "deadline" in text or "timeout" in text or "no route" in text:
        return "Không vào được cổng 9182. Kiểm tra Windows Firewall, tường lửa giữa hai mạng"
    return "Agent trả lời không đúng. Chạy lại cai-dat.ps1 trên máy chủ"


def read_agent(device):
    _, body = _fetch(agent_url(agent.address(device)), AGENT_WAIT)
    if _named(body, "probe_success") == "1":
        return [Line("ok", "Agent", "Đúng chứng chỉ, đọc được số liệu")]
    return [Line("bad", "Agent", _agent_error(body))]


def run(device, profile, account=None, with_agent=False):
    address = device.mgmt_ip
    try:
        # Hỏi cùng lúc để không phải chờ lần lượt.
        with ThreadPoolExecutor(3) as pool:
            reach = pool.submit(ping, address)
            reads = []
            if with_agent:
                reads.append(pool.submit(read_agent, device))
            if account:
                reads.append(pool.submit(snmp, address, account, profile))
            took = reach.result()
            lines = [line for read in reads for line in read.result()]
    except NotReady:
        line = Line("wait", "Bộ đọc số liệu chưa chạy", "Chờ 1 phút rồi thử lại")
        return Result(False, "Chưa thử được, lỗi nằm ở EveSystem.", [line])
    answered = any(line.level == "ok" for line in lines)
    if took is not None:
        detail = f"Trả lời sau {took:.0f} ms" if took >= 1 else "Trả lời dưới 1 ms"
        lines.insert(0, Line("ok", "Kết nối", detail))
    elif answered:
        fix = "Thiết bị không trả lời ping. Cho phép ping từ IP của EveSystem"
        lines.insert(0, Line("bad", "Kết nối", fix))
    else:
        fix = "Không trả lời ping. Kiểm tra IP quản trị, dây mạng, VPN, quy tắc chặn ping"
        lines = [Line("bad", "Kết nối", fix)]
    ok = all(line.level == "ok" for line in lines)
    if ok:
        title = "Thử đạt, đọc được số liệu." if reads else "Thử đạt, thiết bị trả lời."
    elif answered:
        title = "Đọc được một phần, còn chỗ cần sửa."
    elif took is not None:
        title = "Thiết bị còn kết nối, chưa đọc được số liệu."
    else:
        title = "Chưa kết nối được thiết bị."
    return Result(ok, title, lines)
