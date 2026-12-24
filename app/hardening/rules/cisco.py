"""Quy tắc cho Cisco IOS, IOS XE và dòng Cisco Business (SG, CBS)."""

import re

from security.models import Level

from .base import NotUsed, Rule, Unknown, unless

GUIDE = "https://www.cisco.com/c/en/us/support/docs/ip/access-lists/13608-21.html"
BUSINESS = "https://www.cisco.com/c/en/us/support/docs/smb/switches/Cisco-Business-Switching"
SB_PORTS = f"{BUSINESS}/kmgmt-2515-configure-tcp-and-udp-cbs.html"
SB_SNMP = (
    f"{BUSINESS}/kmgmt-2777-configure-simple-network-management-protocol-snmp-communities-cbs.html"
)
SB_PASSWORD = (
    f"{BUSINESS}/KMGMT-2235-configure-password-settings-on-a-switch-through-the-command.html"
)
SB_GUIDE = (
    "https://www.cisco.com/c/en/us/td/docs/switches/lan/csbms/CBS_250_350/Administration-Guide/"
    "cbs-350.pdf"
)
COMMUNITY = r'snmp-server community "?([^"\s]+)"?(.*)'


def numbers(lines):
    return [line.number for line in lines]


def vty(conf):
    if not (found := conf.find(r"line vty")):
        raise Unknown("Bản cấu hình không có mục line vty")
    return found


def communities(conf, pattern=COMMUNITY):
    """[(dòng, tên, phần còn lại)]"""
    found = [(line, re.match(pattern, line.text)) for line in conf.find(pattern)]
    if not found:
        raise NotUsed
    return [(line, match[1], match[2]) for line, match in found]


def public_community(conf):
    return [
        line.number
        for line, name, _ in communities(conf)
        if name.lower() in ("public", "private", "cisco", "ruijie")
    ]


def has_line(pattern, problem):
    return lambda conf: unless(conf.has(pattern), problem)


def no_line(pattern):
    return lambda conf: numbers(conf.find(pattern))


# Cisco IOS.


def telnet(conf):
    found, silent = [], False
    for block in vty(conf):
        line = block.has("transport input")
        if line is None:
            silent = True
        elif re.search(r"\b(telnet|all)\b", line.text):
            found.append(line.number)
    if silent and not found:
        raise Unknown("Mục line vty không ghi transport input, mặc định khác nhau tuỳ bản IOS")
    return found


def vty_acl(conf):
    return [
        block.number
        for block in vty(conf)
        if not block.has(r"(ipv6 )?access-class \S+ in") and not block.has("transport input none")
    ]


def exec_timeout(conf):
    lines = [block.has("exec-timeout") for block in conf.find(r"line (vty|con)")]
    return [
        line.number
        for line in lines
        if line
        and (match := re.match(r"exec-timeout (\d+)", line.text))
        and (int(match[1]) == 0 or int(match[1]) > 15)
    ]


def enable_password(conf):
    if conf.has("enable secret"):
        return []
    return numbers(conf.find("enable password")) or ["Không thấy dòng enable secret"]


def user_password(conf):
    return numbers(line for line in conf.find(r"username \S+ ") if " password " in line.text)


def ssh_version(conf):
    if conf.has("ip ssh version 2"):
        return []
    raise Unknown(
        "Không thấy dòng ip ssh version 2. Bản IOS XE mới chỉ còn SSH 2 nên không cần dòng này, "
        "bản cũ thì cần"
    )


def snmp_write(conf):
    return [line.number for line, _, rest in communities(conf) if re.search(r"\bRW\b", rest, re.I)]


def snmp_acl(conf):
    # Sau RO, RW là số hoặc tên access list.
    return [
        line.number
        for line, _, rest in communities(conf)
        if not re.search(r"\b(RO|RW)\s+(ipv6\s+)?\S+", rest, re.I)
    ]


def install(conf):
    if conf.has("no vstack"):
        return []
    raise Unknown(
        "Không thấy dòng no vstack. Chạy show vstack config, thấy Role: Client thì phải tắt"
    )


IOS_RULES = [
    Rule(
        "telnet",
        Level.HIGH,
        "Cho quản trị bằng Telnet",
        "Telnet gửi mật khẩu dạng chữ rõ. Ai nghe được đường mạng là lấy được mật khẩu switch, "
        "router.",
        "Thử vào được bằng SSH trước, rồi chạy:\nline vty 0 15\ntransport input ssh",
        GUIDE,
        telnet,
    ),
    Rule(
        "vty-khong-acl",
        Level.MEDIUM,
        "Không giới hạn máy được vào quản trị",
        "Máy nào trong mạng cũng tới được màn hình đăng nhập để dò mật khẩu.",
        "Tạo access list gồm dải quản trị, IP của EveSystem, rồi trong line vty 0 15 chạy: "
        "access-class QUAN-TRI in. Thiếu dải đang dùng thì mất kết nối, nên chạy reload in 10 "
        "trước, xong thì reload cancel.",
        GUIDE,
        vty_acl,
    ),
    Rule(
        "het-phien",
        Level.MEDIUM,
        "Phiên quản trị không tự thoát hoặc quá 15 phút",
        "Bỏ quên phiên console, SSH thì người khác dùng tiếp được. Mặc định của hãng là 10 phút.",
        "Trong line con 0, line vty 0 15 chạy: exec-timeout 10 0",
        GUIDE,
        exec_timeout,
    ),
    Rule(
        "enable-secret",
        Level.HIGH,
        "Chưa dùng enable secret",
        "enable password chỉ được che bằng cách rất yếu, ai có file cấu hình là đọc ra được.",
        "Chạy: enable secret <mật khẩu mới>, thử vào enable được rồi chạy: no enable password",
        GUIDE,
        enable_password,
    ),
    Rule(
        "username-password",
        Level.HIGH,
        "Tài khoản lưu mật khẩu kiểu giải ngược được",
        "username ... password lưu mật khẩu dạng chữ rõ hoặc type 7, giải ra trong một giây.",
        "Chạy: no username <tên> rồi username <tên> privilege 15 secret <mật khẩu mới>. Giữ một "
        "phiên đang mở để không tự khoá mình ở ngoài.",
        GUIDE,
        user_password,
    ),
    Rule(
        "che-mat-khau",
        Level.LOW,
        "Chưa bật service password-encryption",
        "Mật khẩu của line, PPP hiện nguyên chữ khi người khác nhìn vào màn hình. Lệnh này chỉ "
        "che cho đỡ lộ, không phải mã hoá mạnh.",
        "Chạy: service password-encryption",
        GUIDE,
        has_line("service password-encryption", "Không thấy dòng service password-encryption"),
    ),
    Rule(
        "http",
        Level.MEDIUM,
        "Trang web quản trị HTTP đang bật",
        "HTTP gửi mật khẩu dạng chữ rõ. Trang web của IOS XE từng bị lợi dụng để chiếm thiết bị.",
        "Chạy: no ip http server. Không dùng trang web thì chạy thêm: no ip http secure-server",
        GUIDE,
        no_line("ip http server"),
    ),
    Rule(
        "ssh-1",
        Level.MEDIUM,
        "Chưa bắt buộc SSH phiên bản 2",
        "SSH phiên bản 1 có điểm yếu cho phép giải mã, sửa nội dung phiên.",
        "Chạy: ip ssh version 2",
        GUIDE,
        ssh_version,
    ),
    Rule(
        "snmp-cong-khai",
        Level.HIGH,
        "SNMP dùng community mặc định",
        "public, private là tên ai cũng thử đầu tiên, đọc được sơ đồ mạng, VLAN, bảng MAC.",
        "Tạo SNMPv3 user có auth, priv, đổi trong mục Giám sát của EveSystem rồi chạy: no "
        "snmp-server community public",
        GUIDE,
        public_community,
    ),
    Rule(
        "snmp-ghi",
        Level.HIGH,
        "SNMP có quyền ghi (RW)",
        "Biết community là sửa được cấu hình thiết bị mà không cần đăng nhập.",
        "Bỏ community RW, EveSystem chỉ cần quyền đọc (RO).",
        GUIDE,
        snmp_write,
    ),
    Rule(
        "snmp-khong-acl",
        Level.MEDIUM,
        "SNMP không giới hạn máy được hỏi",
        "Máy nào biết community cũng đọc được. SNMP v1, v2c gửi community dạng chữ rõ.",
        "Thêm access list chỉ có IP của EveSystem: snmp-server community <tên> RO <access list>",
        GUIDE,
        snmp_acl,
    ),
    Rule(
        "smart-install",
        Level.HIGH,
        "Smart Install có thể đang bật",
        "Cổng 4786 cho phép lấy, thay cấu hình switch mà không cần mật khẩu.",
        "Chạy: no vstack",
        GUIDE,
        install,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.LOW,
        "Chưa gửi nhật ký ra máy khác",
        "Nhật ký chỉ nằm trong bộ nhớ, khởi động lại là mất dấu vết.",
        "Chạy: logging host <IP máy nhận nhật ký>",
        GUIDE,
        has_line(r"logging (host )?(\d|\S+\.)", "Không thấy dòng logging host"),
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ bằng NTP",
        "Giờ sai thì nhật ký các thiết bị không đối chiếu được với nhau.",
        "Chạy: ntp server <IP máy chủ giờ>",
        GUIDE,
        has_line(r"s?ntp server", "Không thấy dòng ntp server"),
    ),
]


# Cisco Business.


def sb_write(conf):
    return [line.number for line, _, rest in communities(conf) if re.search(r"\b(rw|su)\b", rest)]


def sb_hosts(conf):
    # Sau tên là IP của máy được hỏi, không ghi thì ai hỏi cũng được.
    return [
        line.number
        for line, _, rest in communities(conf)
        if not re.search(r"\b\d+\.\d+\.\d+\.\d+\b", rest)
    ]


SB_RULES = [
    Rule(
        "telnet",
        Level.HIGH,
        "Telnet đang bật",
        "Telnet gửi mật khẩu dạng chữ rõ, ai nghe được đường mạng là lấy được mật khẩu switch.",
        "Security > TCP/UDP Services, bật SSH Service, thử vào được rồi bỏ chọn Telnet Service.",
        SB_PORTS,
        no_line("ip telnet server"),
    ),
    Rule(
        "http",
        Level.MEDIUM,
        "Trang quản trị còn mở bằng HTTP",
        "HTTP gửi mật khẩu dạng chữ rõ. Dòng switch này bật sẵn cả HTTP, HTTPS.",
        "Security > TCP/UDP Services, giữ HTTPS Service, bỏ chọn HTTP Service. Vào bằng HTTPS "
        "trước khi bỏ.",
        SB_PORTS,
        has_line("no ip http server", "Không thấy dòng no ip http server, mặc định là bật"),
    ),
    Rule(
        "mat-khau-manh",
        Level.MEDIUM,
        "Đã tắt yêu cầu mật khẩu mạnh",
        "Mặc định switch bắt đặt mật khẩu đủ dài, đủ loại ký tự. Tắt đi thì đặt được mật khẩu dễ "
        "đoán.",
        "Security > Password Strength, bật Password Complexity Settings.",
        SB_PASSWORD,
        no_line("no passwords complexity enable"),
    ),
    Rule(
        "snmp-cong-khai",
        Level.HIGH,
        "SNMP dùng community mặc định",
        "public, private là tên ai cũng thử đầu tiên, đọc được VLAN, bảng MAC, cổng đang nối.",
        "SNMP > Communities, xoá community này. Dùng SNMPv3 ở SNMP > Users rồi đổi trong mục Giám "
        "sát của EveSystem.",
        SB_SNMP,
        public_community,
    ),
    Rule(
        "snmp-ghi",
        Level.HIGH,
        "SNMP có quyền ghi",
        "Biết community là sửa được cấu hình switch mà không cần đăng nhập.",
        "SNMP > Communities, sửa Access Mode thành Read Only.",
        SB_SNMP,
        sb_write,
    ),
    Rule(
        "snmp-khong-gioi-han",
        Level.MEDIUM,
        "SNMP không giới hạn máy được hỏi",
        "Máy nào biết community cũng đọc được thông tin switch.",
        "SNMP > Communities, mục SNMP Management Station chọn User Defined, nhập IP của EveSystem.",
        SB_SNMP,
        sb_hosts,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.LOW,
        "Chưa gửi nhật ký ra máy khác",
        "Nhật ký chỉ nằm trong switch, khởi động lại hoặc hỏng máy là mất.",
        "Administration > System Log > Remote Log Servers, thêm IP máy nhận nhật ký.",
        SB_GUIDE,
        has_line("logging host", "Không thấy dòng logging host"),
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ",
        "Giờ sai thì nhật ký các thiết bị không đối chiếu được với nhau.",
        "Administration > Time Settings > SNTP Unicast, thêm máy chủ giờ.",
        SB_GUIDE,
        has_line("sntp (server|anycast|broadcast)", "Không thấy dòng sntp server"),
    ),
]
