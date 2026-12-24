"""Quy tắc cho Aruba (ArubaOS-Switch, AOS-CX) và Ruijie."""

import re

from security.models import Level

from .base import NotUsed, Rule, Unknown, unless
from .cisco import (
    communities,
    enable_password,
    exec_timeout,
    has_line,
    no_line,
    telnet,
    user_password,
)

OS_GUIDE = "https://support.hpe.com/hpesc/public/docDisplay?docId=a00056155en_us"
CX_GUIDE = "https://arubanetworking.hpe.com/techdocs/AOS-CX/10.15/PDF/hardening.pdf"
# Bản Command Reference của hãng ghi rõ dịch vụ nào bật sẵn, do nhà phân phối đăng lại.
RUIJIE = "https://www.businesscom.cz/images_obsah/ruijie/rg-s6120-rgos-com.-ref.-r12.1.pdf"
RUIJIE_COOKBOOK = "https://www.ruijie.com/en-global/support/documents/slide_58401/"
SNMP_WHY = "Tên mặc định ai cũng biết, đọc được VLAN, bảng MAC, máy đang nối vào từng cổng."
LOG_WHY = "Nhật ký chỉ nằm trong switch, khởi động lại hoặc hỏng máy là mất dấu vết."
TIME_WHY = "Giờ sai thì nhật ký các thiết bị không đối chiếu được với nhau."
TELNET_WHY = "Telnet gửi mật khẩu dạng chữ rõ, ai nghe được đường mạng là lấy được mật khẩu switch."


def _logging(problem="Không thấy dòng logging có IP máy nhận"):
    return has_line(r"logging (server |host )?(vrf \S+ )?\d+\.", problem)


# ArubaOS-Switch.


def os_password(conf):
    if conf.has("password manager") or conf.has("aaa authentication (ssh|login)"):
        return []
    raise Unknown(
        "Không thấy dòng password manager. Có bản firmware không hiện dòng này, hãy thử đăng nhập "
        "bằng tài khoản manager không gõ mật khẩu"
    )


def os_community(conf):
    if conf.has("snmpv3 only") or conf.has("no snmp-server enable"):
        raise NotUsed
    return communities(conf)


def os_public(conf):
    return [line.number for line, name, _ in os_community(conf) if name.lower() == "public"]


def os_write(conf):
    return [line.number for line, _, rest in os_community(conf) if "unrestricted" in rest.lower()]


OS_RULES = [
    Rule(
        "telnet",
        Level.HIGH,
        "Telnet đang bật",
        TELNET_WHY + " Dòng switch này bật sẵn Telnet.",
        "Thử vào được bằng SSH trước, rồi chạy:\nip ssh\nno telnet-server\nwrite memory",
        OS_GUIDE,
        has_line("no telnet-server", "Không thấy dòng no telnet-server, mặc định là bật"),
    ),
    Rule(
        "http",
        Level.MEDIUM,
        "Trang quản trị còn mở bằng HTTP",
        "HTTP gửi mật khẩu dạng chữ rõ.",
        "Tạo chứng chỉ rồi chạy: web-management ssl. Vào được bằng HTTPS thì chạy: no "
        "web-management plaintext. Không dùng trang web thì chạy: no web-management",
        OS_GUIDE,
        has_line("no web-management", "Không thấy dòng no web-management, mặc định là bật"),
    ),
    Rule(
        "mat-khau-manager",
        Level.CRITICAL,
        "Có thể chưa đặt mật khẩu manager",
        "Switch mới không có mật khẩu, ai tới được là quản trị được.",
        "Chạy: password manager user-name <tên>, nhập mật khẩu hai lần.",
        OS_GUIDE,
        os_password,
    ),
    Rule(
        "gioi-han-quan-tri",
        Level.MEDIUM,
        "Không giới hạn máy được vào quản trị",
        "Máy nào trong mạng cũng tới được màn hình đăng nhập để dò mật khẩu.",
        "Chạy: ip authorized-managers <dải IP quản trị> <mask> access manager. Thêm cả IP của "
        "EveSystem. Thiếu dải đang dùng thì mất kết nối.",
        OS_GUIDE,
        has_line("ip authorized-managers", "Không thấy dòng ip authorized-managers"),
    ),
    Rule(
        "snmp-cong-khai",
        Level.HIGH,
        "SNMP dùng community public",
        SNMP_WHY,
        "Tạo snmpv3 user, đổi trong mục Giám sát của EveSystem rồi chạy: no snmp-server community "
        "public",
        OS_GUIDE,
        os_public,
    ),
    Rule(
        "snmp-ghi",
        Level.HIGH,
        "SNMP có quyền ghi (unrestricted)",
        "Biết community là sửa được cấu hình switch mà không cần đăng nhập.",
        'Chạy: snmp-server community "<tên>" restricted, hoặc bỏ community rồi dùng snmpv3 only.',
        OS_GUIDE,
        os_write,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.LOW,
        "Chưa gửi nhật ký ra máy khác",
        LOG_WHY,
        "Chạy: logging <IP máy nhận nhật ký>",
        OS_GUIDE,
        _logging(),
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ",
        TIME_WHY,
        "Chạy:\ntimesync ntp\nntp unicast\nntp server <IP máy chủ giờ> iburst\nntp enable",
        OS_GUIDE,
        has_line(
            "(sntp|ntp) (server|unicast|broadcast)", "Không thấy dòng sntp server, ntp server"
        ),
    ),
]


# AOS-CX.


def _cx_communities(conf):
    if not conf.has("snmp-server vrf"):
        raise NotUsed
    if conf.has("snmp-server snmpv3-only"):
        return []
    return conf.find(r"snmp-server community")


def cx_public(conf):
    found = _cx_communities(conf)
    if not found and not conf.has("snmp-server snmpv3-only"):
        return ["Đã bật SNMP mà không đặt community, switch dùng tên mặc định public"]
    return [line.number for line in found if line.text.split()[-1].lower() == "public"]


def cx_write(conf):
    return [line.number for line in _cx_communities(conf) if line.has("access-level rw")]


def cx_complexity(conf):
    on = any(line.has("enable") for line in conf.find("password complexity"))
    return unless(on, "Chưa bật password complexity")


def cx_timeout(conf):
    found = []
    for block in conf.find("cli-session"):
        line = block.has(r"timeout \d+")
        if line and not 0 < int(line.text.split()[1]) <= 15:
            found.append(line.number)
    return found


CX_RULES = [
    Rule(
        "telnet",
        Level.HIGH,
        "Telnet đang bật",
        TELNET_WHY + " Dòng switch này tắt sẵn Telnet, đã có người bật lên.",
        "Thử vào được bằng SSH trước, rồi chạy: no telnet server vrf <tên vrf>",
        CX_GUIDE,
        no_line("telnet server vrf"),
    ),
    Rule(
        "snmp-cong-khai",
        Level.HIGH,
        "SNMP dùng community public",
        SNMP_WHY,
        "Tạo snmpv3 user, đổi trong mục Giám sát của EveSystem rồi chạy: snmp-server snmpv3-only",
        CX_GUIDE,
        cx_public,
    ),
    Rule(
        "snmp-ghi",
        Level.HIGH,
        "SNMP có quyền ghi",
        "Biết community là sửa được cấu hình switch mà không cần đăng nhập.",
        "Vào snmp-server community <tên>, chạy: access-level ro",
        CX_GUIDE,
        cx_write,
    ),
    Rule(
        "mat-khau-manh",
        Level.MEDIUM,
        "Chưa bắt buộc mật khẩu mạnh",
        "Mặc định switch cho đặt mật khẩu ngắn, dễ đoán.",
        "Chạy:\npassword complexity\nminimum-length 12\nhistory-count 4\nenable",
        CX_GUIDE,
        cx_complexity,
    ),
    Rule(
        "khoa-khi-sai",
        Level.MEDIUM,
        "Không khoá sau nhiều lần đăng nhập sai",
        "Mặc định không đặt giới hạn nên dò mật khẩu bao nhiêu lần cũng được.",
        "Chạy: aaa authentication login-attempts 5 lockout-time 300",
        CX_GUIDE,
        has_line(
            "aaa authentication (limit-)?login-attempts",
            "Không thấy dòng aaa authentication login-attempts",
        ),
    ),
    Rule(
        "het-phien",
        Level.MEDIUM,
        "Phiên quản trị không tự thoát hoặc quá 15 phút",
        "Bỏ quên phiên thì người khác dùng tiếp được.",
        "Chạy:\ncli-session\ntimeout 10",
        CX_GUIDE,
        cx_timeout,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.LOW,
        "Chưa gửi nhật ký ra máy khác",
        LOG_WHY,
        "Chạy: logging <IP máy nhận nhật ký> include-auditable-events vrf mgmt",
        CX_GUIDE,
        _logging(),
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ",
        TIME_WHY,
        "Chạy: ntp server <IP máy chủ giờ> prefer",
        CX_GUIDE,
        has_line("ntp server", "Không thấy dòng ntp server"),
    ),
]


# Ruijie.


def _service(name, problem):
    """Tài liệu RGOS 12.1 ghi hai dịch vụ này bật sẵn, bản khác có thể khác nên không kết luận."""

    def check(conf):
        if conf.has(f"no enable service {name}"):
            return []
        if found := conf.find(f"enable service {name}"):
            return [line.number for line in found if not re.search(r"\bhttps$", line.text)]
        raise Unknown(problem)

    return check


def ruijie_telnet(conf):
    try:
        return _service("telnet-server", "")(conf)
    except Unknown:
        return telnet(conf)


def ruijie_community(conf):
    """[(dòng, tên, phần còn lại)], tên rỗng khi switch chỉ hiện chuỗi đã mã hoá."""
    found = []
    for line, name, rest in communities(conf):
        if name in ("0", "7") and (parts := rest.split(None, 1)):
            name, rest = parts[0] if name == "0" else "", " ".join(parts[1:])
        found.append((line, name.lower(), rest))
    return found


def ruijie_public(conf):
    rows = ruijie_community(conf)
    if bad := [line.number for line, name, _ in rows if name in ("public", "private", "ruijie")]:
        return bad
    if any(not name for _, name, _ in rows):
        raise Unknown("Switch chỉ hiện community đã mã hoá, tự xem có phải public, ruijie không")
    return []


def ruijie_write(conf):
    return [line.number for line, _, rest in ruijie_community(conf) if re.search(r"\brw\b", rest)]


RUIJIE_RULES = [
    Rule(
        "telnet",
        Level.HIGH,
        "Telnet đang bật",
        TELNET_WHY,
        "Chạy: enable service ssh-server rồi crypto key generate rsa. Thử vào được bằng SSH thì "
        "chạy: no enable service telnet-server",
        RUIJIE,
        ruijie_telnet,
    ),
    Rule(
        "http",
        Level.MEDIUM,
        "Trang quản trị còn mở bằng HTTP",
        "HTTP gửi mật khẩu dạng chữ rõ.",
        "Không dùng trang web thì chạy: no enable service web-server. Còn dùng thì chạy: enable "
        "service web-server https",
        RUIJIE,
        _service(
            "web-server",
            "Bản cấu hình không ghi web-server đang bật hay tắt, chạy show service để xem",
        ),
    ),
    Rule(
        "enable-secret",
        Level.HIGH,
        "Chưa dùng enable secret",
        "Không có enable secret thì vào được chế độ quản trị bằng mật khẩu che yếu, hoặc không cần "
        "mật khẩu.",
        "Chạy: enable secret <mật khẩu mới>",
        RUIJIE,
        enable_password,
    ),
    Rule(
        "username-password",
        Level.MEDIUM,
        "Tài khoản lưu mật khẩu kiểu giải ngược được",
        "username ... password lưu mật khẩu dạng chữ rõ hoặc che yếu, ai có file cấu hình là đọc "
        "ra được.",
        "Bản firmware có hỗ trợ thì dùng: username <tên> secret <mật khẩu mới>. Không có thì giới "
        "hạn người xem được file cấu hình.",
        RUIJIE,
        user_password,
    ),
    Rule(
        "het-phien",
        Level.MEDIUM,
        "Phiên quản trị không tự thoát hoặc quá 15 phút",
        "Bỏ quên phiên thì người khác dùng tiếp được. Mặc định của hãng là 10 phút.",
        "Trong line console 0, line vty 0 35 chạy: exec-timeout 10",
        RUIJIE,
        exec_timeout,
    ),
    Rule(
        "snmp-cong-khai",
        Level.HIGH,
        "SNMP dùng community mặc định",
        SNMP_WHY,
        "Tạo SNMPv3 user, đổi trong mục Giám sát của EveSystem rồi chạy: no snmp-server community "
        "public",
        RUIJIE_COOKBOOK,
        ruijie_public,
    ),
    Rule(
        "snmp-ghi",
        Level.HIGH,
        "SNMP có quyền ghi (rw)",
        "Biết community là sửa được cấu hình switch mà không cần đăng nhập.",
        "Đổi community sang ro, EveSystem chỉ cần quyền đọc.",
        RUIJIE_COOKBOOK,
        ruijie_write,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.LOW,
        "Chưa gửi nhật ký ra máy khác",
        LOG_WHY,
        "Chạy: logging server <IP máy nhận nhật ký>",
        RUIJIE_COOKBOOK,
        _logging(),
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ",
        TIME_WHY,
        "Chạy: ntp server <IP máy chủ giờ>",
        RUIJIE_COOKBOOK,
        has_line("(sntp|ntp) server", "Không thấy dòng ntp server"),
    ),
]
