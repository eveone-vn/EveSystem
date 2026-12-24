"""Quy tắc cho FortiGate. Lệnh show chỉ hiện giá trị khác mặc định, nên quy tắc phải biết mặc định.

Các giá trị mặc định dưới đây lấy theo tài liệu FortiOS 7.4.
"""

from security.models import Level

from .base import NotUsed, Rule, Unknown, unless

BEST = "https://docs.fortinet.com/document/fortigate/7.4.0/best-practices/555436"
GUIDE = "https://docs.fortinet.com/document/fortigate/6.4.0/hardening-your-fortigate"
HARDEN = f"{GUIDE}/582009"
POLICY = "https://docs.fortinet.com/document/fortigate/7.4.0/best-practices/862226/policies"
SNMP = (
    "https://docs.fortinet.com/document/fortigate/7.0.2/administration-guide/547825/"
    "snmp-v1-v2c-communities"
)
PHASE1 = (
    "https://docs.fortinet.com/document/fortigate/7.4.3/administration-guide/790613/"
    "phase-1-configuration"
)
ANYWHERE = {"0.0.0.0 0.0.0.0", "0.0.0.0/0"}
MANAGE = {"http", "https", "ssh", "telnet"}
IDLE_MINUTES = 10


def _global(conf):
    """Bản đọc bằng tài khoản thiếu quyền không có mục này, khi đó không kết luận gì."""
    if not (found := conf.sections("system global")):
        raise Unknown("Bản cấu hình không có mục system global, tài khoản đọc có thể thiếu quyền")
    return found[0]


def _admins(conf):
    if not (found := conf.edits("system admin")):
        raise Unknown("Bản cấu hình không có mục system admin, tài khoản đọc có thể thiếu quyền")
    return found


def _allows(node, services):
    return services & set(node.words("allowaccess"))


def _is_wan(node):
    return node.get("role") == "wan" or node.name.lower().startswith("wan")


def plain_admin(conf):
    return [
        n.at("allowaccess")
        for n in conf.edits("system interface")
        if _allows(n, {"http", "telnet"})
    ]


def admin_on_wan(conf):
    return [
        node.at("allowaccess")
        for node in conf.edits("system interface")
        if _is_wan(node) and _allows(node, MANAGE)
    ]


def trusted_hosts(conf):
    found = []
    for node in _admins(conf):
        hosts = [node.get(name) for name in node.sets if name.startswith("trusthost")]
        if not hosts or set(hosts) & ANYWHERE:
            found.append(node.line)
    for node in conf.edits("system api-user"):
        if not any(kid.name == "trusthost" and kid.kids for kid in node.kids):
            found.append(node.line)
    return found


def two_factor(conf):
    return [
        node.line
        for node in _admins(conf)
        if node.get("two-factor", "disable") == "disable"
        and node.get("remote-auth") != "enable"
        and node.get("peer-auth") != "enable"
    ]


def admin_name(conf):
    return [node.line for node in _admins(conf) if node.name == "admin"]


def idle_timeout(conf):
    node = _global(conf)
    return [node.at("admintimeout")] if int(node.get("admintimeout", "5")) > IDLE_MINUTES else []


def lockout(conf):
    node, found = _global(conf), []
    if int(node.get("admin-lockout-threshold", "3")) > 5:
        found.append(node.at("admin-lockout-threshold"))
    if int(node.get("admin-lockout-duration", "60")) < 60:
        found.append(node.at("admin-lockout-duration"))
    return found


def strong_crypto(conf):
    node = _global(conf)
    return [node.at("strong-crypto")] if node.get("strong-crypto") == "disable" else []


def static_keys(conf):
    node = _global(conf)
    if node.get("ssl-static-key-ciphers", "enable") == "disable":
        return []
    return ["Không thấy dòng set ssl-static-key-ciphers disable, mặc định là enable"]


def admin_tls(conf):
    node = _global(conf)
    old = {"tlsv1-0", "tlsv1-1"} & set(node.words("admin-https-ssl-versions"))
    return [node.at("admin-https-ssl-versions")] if old else []


def usb_install(conf):
    nodes = conf.sections("system auto-install")
    done = nodes and all(
        nodes[0].get(name) == "disable" for name in ("auto-install-config", "auto-install-image")
    )
    return unless(done, "Chưa tắt auto-install-config, auto-install-image")


def private_key(conf):
    on = _global(conf).get("private-data-encryption") == "enable"
    return unless(on, "Không thấy dòng set private-data-encryption enable")


def password_policy(conf):
    nodes = conf.sections("system password-policy")
    on = any(node.get("status") == "enable" for node in nodes)
    return unless(on, "Chưa bật system password-policy")


def _policies(conf):
    return [
        node
        for node in conf.edits("firewall policy")
        if node.get("action") == "accept" and node.get("status") != "disable"
    ]


def open_policy(conf):
    """Ra Internet thì hãng cho phép dùng all, nên chỉ xét khi cả dịch vụ cũng là ALL."""
    return [
        node.line
        for node in _policies(conf)
        if "all" in node.words("srcaddr")
        and "all" in node.words("dstaddr")
        and "ALL" in node.words("service")
    ]


def any_interface(conf):
    return [
        node.line
        for node in _policies(conf)
        if "any" in (*node.words("srcintf"), *node.words("dstintf"))
    ]


def _communities(conf):
    found = [
        node for node in conf.edits("system snmp community") if node.get("status") != "disable"
    ]
    if not found:
        raise NotUsed
    return found


def snmp_plain(conf):
    return [node.line for node in _communities(conf)]


def snmp_public(conf):
    return [
        node.at("name")
        for node in _communities(conf)
        if node.get("name").lower() in ("public", "private")
    ]


def vpn_tls(conf):
    nodes = conf.sections("vpn ssl settings")
    if not nodes or all(node.get("status") == "disable" for node in nodes):
        raise NotUsed
    return [
        node.at("ssl-min-proto-ver")
        for node in nodes
        if node.get("ssl-min-proto-ver") in ("tls1-0", "tls1-1")
    ]


def weak_ipsec(conf):
    names = ("phase1-interface", "phase1", "phase2-interface", "phase2")
    nodes = [node for name in names for node in conf.edits(f"vpn ipsec {name}")]
    if not nodes:
        raise NotUsed
    found = []
    for node in nodes:
        if any(
            set(word.split("-")) & {"des", "3des", "md5", "null"} for word in node.words("proposal")
        ):
            found.append(node.at("proposal"))
        if {"1", "2", "5"} & set(node.words("dhgrp")):
            found.append(node.at("dhgrp"))
    return found


def clock(conf):
    if not (nodes := conf.sections("system ntp")):
        raise Unknown("Bản cấu hình không có mục system ntp")
    return [] if nodes[0].get("ntpsync") == "enable" else [nodes[0].at("ntpsync")]


def remote_log(conf):
    places = [
        f"log {name} setting"
        for kind in ("syslogd", "fortianalyzer")
        for name in (kind, *(f"{kind}{n}" for n in (2, 3, 4)))
    ]
    places += ["log fortianalyzer-cloud setting", "log fortiguard setting"]
    on = any(node.get("status") == "enable" for name in places for node in conf.sections(name))
    return unless(on, "Không thấy syslogd, fortianalyzer, fortiguard nào đang bật")


RULES = [
    Rule(
        "quan-tri-khong-ma-hoa",
        Level.HIGH,
        "Cho quản trị bằng HTTP hoặc Telnet",
        "HTTP, Telnet gửi mật khẩu quản trị dạng chữ rõ. Ai nghe được đường mạng là lấy được "
        "mật khẩu tường lửa.",
        "Network > Interfaces, mở interface, mục Administrative Access bỏ chọn HTTP, TELNET. "
        "Giữ HTTPS, SSH. Kiểm tra vào được bằng HTTPS trước khi bỏ HTTP để không mất đường quản "
        "trị.",
        HARDEN,
        plain_admin,
    ),
    Rule(
        "quan-tri-tu-internet",
        Level.CRITICAL,
        "Mở cổng quản trị trên interface ra Internet",
        "Trang đăng nhập tường lửa lộ ra Internet thì bị dò mật khẩu liên tục, có lỗ hổng mới là "
        "bị tấn công ngay.",
        "Network > Interfaces, mở interface WAN, mục Administrative Access bỏ chọn HTTPS, HTTP, "
        "SSH, TELNET. Quản trị từ xa thì đi qua VPN. Đang quản trị qua chính đường WAN này thì "
        "phải "
        "có đường khác trước, nếu không sẽ mất kết nối.",
        HARDEN,
        admin_on_wan,
    ),
    Rule(
        "trusted-hosts",
        Level.HIGH,
        "Tài khoản quản trị không giới hạn IP",
        "Không đặt Trusted Hosts thì lộ mật khẩu là đăng nhập được từ bất kỳ máy nào tới được "
        "tường lửa.",
        "System > Administrators, mở từng tài khoản, bật Restrict login to trusted hosts, nhập dải "
        "IP của máy quản trị, IP của EveSystem. Nhập thiếu dải đang dùng thì mất kết nối, nên giữ "
        "một phiên đang mở để sửa lại.",
        HARDEN,
        trusted_hosts,
    ),
    Rule(
        "hai-lop",
        Level.MEDIUM,
        "Tài khoản quản trị chưa bật xác thực hai lớp",
        "Chỉ có mật khẩu thì bị lừa lấy hoặc dùng lại mật khẩu là mất quyền quản trị tường lửa.",
        "System > Administrators, mở tài khoản, bật Two-factor Authentication (FortiToken hoặc "
        "email). Tài khoản chỉ đọc của EveSystem không bật được, hãy giới hạn IP rồi chấp nhận rủi "
        "ro cho mục này.",
        HARDEN,
        two_factor,
    ),
    Rule(
        "ten-admin",
        Level.LOW,
        "Còn tài khoản mang tên mặc định admin",
        "Kẻ dò mật khẩu luôn thử tên admin trước. Đổi tên thì phải đoán cả tên lẫn mật khẩu.",
        "System > Administrators, tạo tài khoản super_admin tên khác, đăng nhập thử bằng tài khoản "
        "mới rồi mới xoá hoặc đổi tên admin.",
        HARDEN,
        admin_name,
    ),
    Rule(
        "het-phien",
        Level.MEDIUM,
        f"Phiên quản trị để không quá {IDLE_MINUTES} phút mới tự thoát",
        "Quên đăng xuất thì người khác ngồi vào máy là quản trị được tường lửa. Mặc định của hãng "
        "là 5 phút.",
        "System > Settings, mục Administration Settings, đặt Idle timeout là 5 phút.",
        HARDEN,
        idle_timeout,
    ),
    Rule(
        "khoa-khi-sai",
        Level.MEDIUM,
        "Khoá đăng nhập sau nhiều lần sai đang quá lỏng",
        "Cho thử sai nhiều lần hoặc khoá quá ngắn thì dò mật khẩu nhanh hơn. Mặc định của hãng là "
        "khoá 60 giây sau 3 lần sai.",
        "Chạy trong CLI:\nconfig system global\nset admin-lockout-threshold 3\n"
        "set admin-lockout-duration 300\nend",
        HARDEN,
        lockout,
    ),
    Rule(
        "strong-crypto",
        Level.HIGH,
        "Đã tắt strong-crypto",
        "Khi tắt, HTTPS cùng SSH của tường lửa chấp nhận thuật toán cũ đã bị phá.",
        "Chạy trong CLI:\nconfig system global\nset strong-crypto enable\nend\n"
        "Trình duyệt, phần mềm SSH quá cũ sẽ không vào được nữa.",
        BEST,
        strong_crypto,
    ),
    Rule(
        "ssl-static-key",
        Level.LOW,
        "Còn cho dùng static key ciphers",
        "Với loại mã hoá này, lộ khoá riêng của tường lửa là giải mã được mọi dữ liệu đã ghi lại "
        "từ trước.",
        "Chạy trong CLI:\nconfig system global\nset ssl-static-key-ciphers disable\nend",
        BEST,
        static_keys,
    ),
    Rule(
        "admin-tls-cu",
        Level.MEDIUM,
        "Trang quản trị còn nhận TLS 1.0, TLS 1.1",
        "Hai phiên bản này đã bị ngừng dùng vì có điểm yếu đã biết.",
        "Chạy trong CLI:\nconfig system global\nset admin-https-ssl-versions tlsv1-2 tlsv1-3\nend",
        HARDEN,
        admin_tls,
    ),
    Rule(
        "usb-tu-nap",
        Level.LOW,
        "Còn tự nạp cấu hình, firmware từ USB",
        "Người tới được tủ mạng cắm USB rồi khởi động lại là thay được cấu hình tường lửa.",
        "Chạy trong CLI:\nconfig system auto-install\nset auto-install-config disable\n"
        "set auto-install-image disable\nend",
        BEST,
        usb_install,
    ),
    Rule(
        "ma-hoa-bi-mat",
        Level.LOW,
        "Chưa đặt khoá riêng để mã hoá mật khẩu trong file cấu hình",
        "Mật khẩu trong file cấu hình được mã hoá bằng khoá giống nhau trên mọi thiết bị của hãng, "
        "nên ai có file là giải được.",
        "Bật private-data-encryption trong CLI theo tài liệu của hãng. Backup trước. Cất khoá "
        "ngoài "
        "tường lửa vì mất khoá thì không khôi phục được file cấu hình sang máy khác.",
        BEST,
        private_key,
    ),
    Rule(
        "quy-tac-mat-khau",
        Level.MEDIUM,
        "Chưa đặt quy tắc mật khẩu cho quản trị",
        "Không có quy tắc thì đặt được mật khẩu ngắn, dễ đoán.",
        "System > Settings, mục Password Policy, chọn Admin, đặt tối thiểu 12 ký tự, có chữ hoa, "
        "chữ thường, số.",
        f"{GUIDE}/280807",
        password_policy,
    ),
    Rule(
        "policy-mo-het",
        Level.MEDIUM,
        "Policy cho mọi nguồn, mọi đích, mọi dịch vụ",
        "Policy kiểu này coi như không có tường lửa ở đoạn đó. Máy nhiễm mã độc đi được khắp nơi.",
        "Policy & Objects > Firewall Policy, mở policy, thu hẹp Source, Destination, Service về "
        "đúng thứ cần dùng. Xem Forward Traffic trong một tuần trước khi thu hẹp để không chặn "
        "nhầm. "
        "Policy ra Internet thì hãng cho phép Destination là all, nhưng vẫn nên giới hạn Source, "
        "Service.",
        POLICY,
        open_policy,
    ),
    Rule(
        "policy-any-interface",
        Level.MEDIUM,
        "Policy dùng interface any",
        "Policy áp lên mọi interface, kể cả VPN hoặc mạng khách thêm về sau mà không ai để ý.",
        "Policy & Objects > Firewall Policy, mở policy, chọn đúng Incoming Interface, Outgoing "
        "Interface.",
        POLICY,
        any_interface,
    ),
    Rule(
        "snmp-cong-khai",
        Level.HIGH,
        "SNMP dùng community public hoặc private",
        "Đây là tên mặc định ai cũng biết, đọc được sơ đồ mạng, interface, bảng định tuyến.",
        "System > SNMP, xoá community này. Chuyển sang SNMP v3 rồi đổi trong mục Giám sát của "
        "EveSystem.",
        SNMP,
        snmp_public,
    ),
    Rule(
        "snmp-v1-v2c",
        Level.MEDIUM,
        "Còn dùng SNMP v1, v2c",
        "Hai phiên bản này gửi community dạng chữ rõ, không mã hoá.",
        "System > SNMP, tạo SNMP v3 user có Authentication, Private, thử đọc được từ EveSystem rồi "
        "mới xoá SNMP v1/v2c community.",
        SNMP,
        snmp_plain,
    ),
    Rule(
        "ssl-vpn-tls-cu",
        Level.HIGH,
        "SSL VPN còn nhận TLS 1.0, TLS 1.1",
        "Cổng VPN nằm trên Internet mà nhận mã hoá cũ thì dễ bị nghe lén, hạ cấp kết nối.",
        "Chạy trong CLI:\nconfig vpn ssl settings\nset ssl-min-proto-ver tls1-2\nend\n"
        "FortiClient quá cũ có thể không nối được nữa.",
        BEST,
        vpn_tls,
    ),
    Rule(
        "ipsec-yeu",
        Level.MEDIUM,
        "IPsec còn dùng DES, 3DES, MD5 hoặc DH group 1, 2, 5",
        "Các thuật toán này đã yếu so với máy tính hiện nay, dữ liệu VPN ghi lại có thể bị giải "
        "mã.",
        "VPN > IPsec Tunnels, mở tunnel, Phase 1 cùng Phase 2 chọn AES256, SHA256, DH group 14 trở "
        "lên. Phải đổi cả hai đầu cùng lúc, trong lúc đổi thì mất VPN.",
        PHASE1,
        weak_ipsec,
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ bằng NTP",
        "Giờ sai thì nhật ký không đối chiếu được, chứng chỉ, mã đăng nhập hai lớp cũng lỗi.",
        "System > Settings, mục System Time, chọn Synchronize with NTP Server.",
        f"{GUIDE}/948443",
        clock,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.LOW,
        "Chưa gửi nhật ký ra máy khác",
        "Nhật ký chỉ nằm trên tường lửa thì khởi động lại, hỏng máy hoặc bị xoá là mất dấu vết.",
        "Log & Report > Log Settings, bật Send logs to syslog rồi nhập IP máy nhận nhật ký.",
        f"{GUIDE}/717996",
        remote_log,
    ),
]
