"""Quy tắc cho MikroTik RouterOS 6, 7. Bản xuất chỉ ghi giá trị khác mặc định, như FortiGate."""

from security.models import Level

from .base import NotUsed, Rule, unless

DOCS = "https://manual.mikrotik.com/docs"
SECURE = f"{DOCS}/getting-started/securing-your-router"
SNMP = f"{DOCS}/diagnostics-monitoring-and-troubleshooting/snmp/"
OFF = ("no", "disabled")
EVERYWHERE = {"", "0.0.0.0/0", "::/0", "0.0.0.0/0,::/0"}


def _service(conf, name):
    """(đang bật, địa chỉ được vào, số dòng). Mọi dịch vụ mặc định bật, không giới hạn địa chỉ."""
    disabled, line = conf.setting("ip service", "disabled", "no", name)
    # RouterOS mới đổi tên thuộc tính address thành available-from.
    for key in ("address", "available-from"):
        address, place = conf.setting("ip service", key, "", name)
        if address:
            break
    return disabled not in ("yes", "true"), address, place or line


def _services(conf, names, is_bad):
    found = []
    for name in names:
        is_on, address, line = _service(conf, name)
        if is_on and is_bad(address):
            found.append(line or f"Dịch vụ {name} đang bật theo mặc định, không giới hạn địa chỉ")
    return found


def plain_services(conf):
    return _services(conf, ("telnet", "ftp", "www", "api"), lambda address: True)


def open_services(conf):
    return _services(conf, ("ssh", "winbox"), lambda address: address in EVERYWHERE)


def _drops_input(conf):
    return any(
        rule.is_on
        and rule.get("chain") == "input"
        and rule.get("action") in ("drop", "reject")
        # Chặn gói hỏng, chặn một vài địa chỉ thì chưa phải là chặn phần còn lại.
        and rule.get("connection-state") != "invalid"
        and not rule.get("src-address-list")
        and not rule.get("src-address")
        for rule in conf.find("ip firewall filter", "add")
    )


def input_drop(conf):
    return unless(_drops_input(conf), "Không thấy luật drop nào ở chain input chặn phần còn lại")


def dns_open(conf):
    value, line = conf.setting("ip dns", "allow-remote-requests", "no")
    return [line] if value == "yes" and not _drops_input(conf) else []


def _off(menu, name, message, default="yes", on=("yes",)):
    """Tính năng mặc định đang bật, hoặc bị bật thêm."""

    def check(conf):
        value, line = conf.setting(menu, name, default)
        return [line or message] if value in on else []

    return check


def mac_server(conf):
    found = []
    for menu, label in (
        ("tool mac-server", "MAC Telnet"),
        ("tool mac-server mac-winbox", "MAC WinBox"),
    ):
        value, line = conf.setting(menu, "allowed-interface-list", "all")
        if value == "all":
            found.append(line or f"{label} nhận kết nối trên mọi interface theo mặc định")
    return found


def discovery(conf):
    value, line = conf.setting(
        "ip neighbor discovery-settings", "discover-interface-list", "static"
    )
    if value in ("all", "static", "dynamic", "!dynamic"):
        return [line or "Neighbor Discovery chạy trên mọi interface theo mặc định"]
    return []


def _snmp_is_on(conf):
    if conf.setting("snmp", "enabled", "no")[0] != "yes":
        raise NotUsed


def snmp_public(conf):
    _snmp_is_on(conf)
    renamed = [c for c in conf.find("snmp community", "set") if c.get("name", "public") != "public"]
    blocked = [c for c in conf.find("snmp community", "set") if c.get("read-access") == "no"]
    added = [c.line for c in conf.find("snmp community", "add") if c.get("name") == "public"]
    if renamed or blocked:
        return added
    return added or ["Community mặc định public còn nguyên"]


def snmp_open(conf):
    _snmp_is_on(conf)
    return [
        c.line
        for c in conf.find("snmp community")
        if c.get("addresses") in EVERYWHERE and c.get("read-access") != "no" and c.is_on
    ]


def clock(conf):
    is_on = conf.setting("system ntp client", "enabled", "no")[0] == "yes"
    return unless(is_on, "NTP Client chưa bật")


def remote_log(conf):
    remote = {"remote"} | {
        c.get("name")
        for c in conf.find("system logging action", "add")
        if c.get("target") == "remote"
    }
    on = any(c.is_on and c.get("action") in remote for c in conf.find("system logging"))
    return unless(on, "Không thấy luật nhật ký nào gửi tới máy khác")


RULES = [
    Rule(
        "dich-vu-khong-ma-hoa",
        Level.HIGH,
        "Telnet, FTP, WebFig HTTP hoặc API không mã hoá đang bật",
        "Các dịch vụ này gửi mật khẩu dạng chữ rõ, lại là đích dò mật khẩu quen thuộc của botnet "
        "chuyên đánh MikroTik.",
        "WinBox: IP > Services, chọn telnet, ftp, www, api rồi bấm Disable. Phần mềm nào đang dùng "
        "api thì chuyển sang api-ssl trước. Dùng Safe Mode khi sửa.",
        SECURE,
        plain_services,
    ),
    Rule(
        "dich-vu-khong-gioi-han",
        Level.MEDIUM,
        "SSH hoặc WinBox nhận kết nối từ mọi địa chỉ",
        "Không giới hạn địa chỉ thì firewall sai một dòng là cổng quản trị lộ ra ngoài.",
        "WinBox: IP > Services, mở ssh, winbox, ô Available From nhập dải IP quản trị cùng IP của "
        "EveSystem. Nhập thiếu dải đang dùng thì mất kết nối, nên bấm Safe Mode trước.",
        SECURE,
        open_services,
    ),
    Rule(
        "chan-input",
        Level.CRITICAL,
        "Firewall không chặn kết nối vào chính router",
        "Không có luật drop ở chain input thì ai tới được router cũng gõ cửa được mọi dịch vụ, kể "
        "cả từ Internet.",
        "WinBox: IP > Firewall > Filter Rules. Thứ tự: accept established,related; accept từ dải "
        "quản trị; cuối cùng drop chain input. Bấm Safe Mode trước, sai thứ tự là mất kết nối.",
        SECURE,
        input_drop,
    ),
    Rule(
        "dns-mo",
        Level.HIGH,
        "DNS của router trả lời cho cả Internet",
        "Router bị lợi dụng để tấn công nơi khác, tốn băng thông, IP công ty bị đưa vào danh sách "
        "đen.",
        "WinBox: IP > DNS, bỏ chọn Allow Remote Requests nếu không dùng. Còn dùng cho mạng trong "
        "thì thêm luật chặn input từ cổng Internet.",
        SECURE,
        dns_open,
    ),
    Rule(
        "mac-server",
        Level.MEDIUM,
        "Cho quản trị bằng địa chỉ MAC trên mọi interface",
        "Máy cắm chung một switch vào được trang đăng nhập router dù firewall đã chặn IP.",
        "WinBox: Tools > MAC Server, mục MAC Telnet Server chọn none, MAC WinBox Server chọn danh "
        "sách interface quản trị.",
        SECURE,
        mac_server,
    ),
    Rule(
        "neighbor-discovery",
        Level.LOW,
        "Router tự giới thiệu mình trên mọi interface",
        "Lộ tên, phiên bản RouterOS cho mạng khách, nhà mạng, giúp chọn đúng lỗ hổng để đánh.",
        "WinBox: IP > Neighbors > Discovery Settings, chọn danh sách interface quản trị.",
        SECURE,
        discovery,
    ),
    Rule(
        "bandwidth-server",
        Level.LOW,
        "Bandwidth Test Server đang bật",
        "Người có tài khoản chạy thử tốc độ là làm nghẽn router. Hãng khuyên tắt khi chạy thật.",
        "WinBox: Tools > BTest Server, bỏ chọn Enabled.",
        SECURE,
        _off("tool bandwidth-server", "enabled", "Bandwidth Test Server bật theo mặc định"),
    ),
    Rule(
        "ssh-yeu",
        Level.LOW,
        "SSH chưa bật strong-crypto",
        "SSH còn nhận thuật toán yếu.",
        "Chạy trong Terminal: /ip ssh set strong-crypto=yes",
        SECURE,
        _off(
            "ip ssh",
            "strong-crypto",
            "strong-crypto đang tắt theo mặc định",
            default="no",
            on=("no",),
        ),
    ),
    Rule(
        "socks",
        Level.HIGH,
        "SOCKS proxy đang bật",
        "Mã độc trên MikroTik thường tự bật SOCKS để mượn đường mạng của công ty. Không ai trong "
        "nhóm bật thì coi như router đã bị xâm nhập.",
        "WinBox: IP > SOCKS, bỏ chọn Enabled. Sau đó xem System > Scheduler, System > Scripts, "
        "System > Users có gì lạ không.",
        f"{DOCS}/network-management/socks/",
        _off("ip socks", "enabled", "", default="no"),
    ),
    Rule(
        "web-proxy",
        Level.MEDIUM,
        "Web Proxy đang bật",
        "Để hở thì người ngoài dùng mạng công ty để truy cập, chuyển hướng người dùng tới trang "
        "giả.",
        "WinBox: IP > Web Proxy, bỏ chọn Enabled nếu không dùng.",
        f"{DOCS}/network-management/proxy/",
        _off("ip proxy", "enabled", "", default="no"),
    ),
    Rule(
        "upnp",
        Level.MEDIUM,
        "UPnP đang bật",
        "Máy trong mạng tự mở được cổng ra Internet mà không ai duyệt, mã độc cũng làm được.",
        "WinBox: IP > UPnP, bỏ chọn Enabled. Cần mở cổng nào thì tạo luật NAT cho cổng đó.",
        f"{DOCS}/network-management/",
        _off("ip upnp", "enabled", "", default="no"),
    ),
    Rule(
        "smb",
        Level.MEDIUM,
        "Chia sẻ file SMB trên router đang bật",
        "Dịch vụ SMB của RouterOS từng có lỗ hổng chạy lệnh từ xa. Router không nên làm nơi để "
        "file.",
        "Chạy trong Terminal: /ip smb set enabled=no",
        SECURE,
        _off("ip smb", "enabled", "", default="no"),
    ),
    Rule(
        "snmp-cong-khai",
        Level.HIGH,
        "SNMP dùng community public",
        "Đây là tên mặc định ai cũng biết, đọc được interface, bảng định tuyến, máy đang nối.",
        "WinBox: IP > SNMP > Communities, tạo community mới, Security chọn private, đặt mật khẩu "
        "Authentication, Encryption. Đổi trong mục Giám sát của EveSystem rồi tắt Read Access của "
        "public.",
        SNMP,
        snmp_public,
    ),
    Rule(
        "snmp-khong-gioi-han",
        Level.MEDIUM,
        "SNMP trả lời mọi địa chỉ",
        "Máy nào trong mạng cũng hỏi được thông tin router.",
        "WinBox: IP > SNMP > Communities, ô Addresses nhập IP của EveSystem.",
        SNMP,
        snmp_open,
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ bằng NTP",
        "Nhiều MikroTik không có pin nên khởi động lại là sai giờ, nhật ký không đối chiếu được.",
        "WinBox: System > NTP Client, chọn Enabled, nhập máy chủ giờ.",
        f"{DOCS}/system-information-and-utilities/ntp/",
        clock,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.LOW,
        "Chưa gửi nhật ký ra máy khác",
        "Nhật ký nằm trong RAM của router, khởi động lại là mất.",
        "WinBox: System > Logging > Actions, đặt Remote Address cho remote. Tab Rules thêm dòng "
        "info, warning, error, critical dùng Action remote.",
        f"{DOCS}/diagnostics-monitoring-and-troubleshooting/log/",
        remote_log,
    ),
]
