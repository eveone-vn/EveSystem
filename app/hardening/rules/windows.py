"""Quy tắc cho Windows Server 2016 trở lên. Giá trị lấy từ registry, xem configs/servers.py."""

from security.models import Level

from .base import NotUsed, Rule, Unknown

LEARN = "https://learn.microsoft.com/en-us"
BASELINE = f"{LEARN}/azure/governance/policy/samples/guest-configuration-baseline-windows"
UNSET = "khong-dat"
SERVER_2019, SERVER_2025 = 17763, 26100
PROFILES = {"domain": "Domain", "standard": "Private", "public": "Public"}


def _value(conf, name):
    value = conf.get(name, "khong-doc-duoc")
    if value == "khong-doc-duoc":
        raise Unknown("Tài khoản không đọc được mục này trong registry")
    return value


def _build(conf):
    value = _value(conf, "so-build")
    return int(value) if value.isdigit() else 0


def smb1(conf):
    value = _value(conf, "smb1")
    if value == UNSET:
        # Từ bản 2019 hãng không cài sẵn SMB 1. Bản cũ hơn thì không đặt nghĩa là đang bật.
        return [conf.at("smb1")] if _build(conf) < SERVER_2019 else []
    return [] if value == "0" else [conf.at("smb1")]


def signing(conf):
    return [] if _value(conf, "smb-bat-buoc-ky") == "1" else [conf.at("smb-bat-buoc-ky")]


def nla(conf):
    if _value(conf, "rdp-tat") == "1":
        raise NotUsed
    policy = _value(conf, "rdp-nla-gpo")
    name = "rdp-nla" if policy == UNSET else "rdp-nla-gpo"
    return [] if _value(conf, name) == "1" else [conf.at(name)]


def llmnr(conf):
    return [] if _value(conf, "llmnr") == "0" else [conf.at("llmnr")]


def wdigest(conf):
    return [conf.at("wdigest")] if _value(conf, "wdigest") == "1" else []


def ntlm(conf):
    # Không đặt thì Windows dùng mức 3: gửi NTLMv2 nhưng vẫn nhận LM, NTLM cũ.
    return [] if _value(conf, "ntlm-muc") == "5" else [conf.at("ntlm-muc")]


def firewall(conf):
    found = []
    for name in PROFILES:
        policy = f"tuong-lua-{name}-gpo"
        key = f"tuong-lua-{name}" if _value(conf, policy) == UNSET else policy
        if _value(conf, key) == "0":
            found.append(conf.at(key))
    return found


def auto_logon(conf):
    on = _value(conf, "tu-dang-nhap") == "1" or _value(conf, "tu-dang-nhap-co-mat-khau") == "co"
    return [conf.at("tu-dang-nhap"), conf.at("tu-dang-nhap-co-mat-khau")] if on else []


def spooler(conf):
    if _value(conf, "vai-tro") != "LanmanNT":
        raise NotUsed
    return [] if _value(conf, "spooler") in ("4", UNSET) else [conf.at("spooler")]


def old_tls(conf):
    found, is_new = [], _build(conf) >= SERVER_2025
    for version in ("1.0", "1.1"):
        value = _value(conf, f"tls-{version}")
        if value == UNSET and is_new:
            raise Unknown(
                "Không đặt gì trong registry. Thử nối bằng TLS 1.0 hoặc xem kết quả quét mạng để "
                "biết bản Windows này đã tắt sẵn chưa"
            )
        if value != "0":
            found.append(conf.at(f"tls-{version}"))
    return found


RULES = [
    Rule(
        "smb1",
        Level.CRITICAL,
        "SMB 1 đang bật",
        "WannaCry cùng nhiều mã độc tống tiền lây qua SMB 1. Giao thức này không có cách vá triệt "
        "để, hãng khuyên bỏ.",
        "Kiểm tra máy scan, máy in, NAS cũ có còn dùng SMB 1 không. Sau đó Server Manager > Manage "
        "> Remove Roles and Features > Features, bỏ chọn SMB 1.0/CIFS File Sharing Support rồi "
        "khởi động lại ngoài giờ.",
        f"{LEARN}/windows-server/storage/file-server/troubleshoot/"
        "detect-enable-and-disable-smbv1-v2-v3",
        smb1,
    ),
    Rule(
        "smb-ky",
        Level.MEDIUM,
        "Không bắt buộc ký gói tin SMB",
        "Kẻ trong mạng chuyển tiếp được phiên đăng nhập của người khác để vào file server.",
        "Group Policy: Computer Configuration > Policies > Windows Settings > Security Settings > "
        "Local Policies > Security Options, bật Microsoft network server: Digitally sign "
        "communications (always). Thử với máy scan, NAS cũ trước.",
        f"{LEARN}/troubleshoot/windows-server/networking/overview-server-message-block-signing",
        signing,
    ),
    Rule(
        "rdp-nla",
        Level.HIGH,
        "Remote Desktop không yêu cầu NLA",
        "Không có NLA thì ai cũng mở được màn hình đăng nhập, khai thác được lỗ hổng trước cả khi "
        "gõ mật khẩu.",
        "System Properties > Remote, chọn Allow connections only from computers running Remote "
        "Desktop with Network Level Authentication.",
        f""
        f"{LEARN}/windows-server/remote/remote-desktop-services/remotepc/remote-desktop-allow-access",
        nla,
    ),
    Rule(
        "tuong-lua",
        Level.HIGH,
        "Windows Firewall đang tắt",
        "Mọi dịch vụ trên máy chủ lộ ra mạng. Một máy trạm nhiễm mã độc là lan sang máy chủ được.",
        "Windows Defender Firewall with Advanced Security > Properties, chọn On cho cả Domain, "
        "Private, Public. Trước đó tạo luật cho cổng của ERP, phần mềm đang dùng, bật ngoài giờ.",
        f"{LEARN}/windows/security/operating-system-security/network-security/windows-firewall/",
        firewall,
    ),
    Rule(
        "tu-dang-nhap",
        Level.CRITICAL,
        "Máy chủ tự đăng nhập, mật khẩu nằm trong registry",
        "Mật khẩu lưu dạng chữ rõ, ai đọc được registry là lấy được. Khởi động lại là máy tự mở "
        "sẵn màn hình quản trị.",
        "Chạy regedit, tới HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon, đặt "
        "AutoAdminLogon = 0, xoá DefaultPassword. Đổi mật khẩu tài khoản đó. Phần mềm cần tự chạy "
        "thì chuyển thành Service hoặc Task Scheduler.",
        f"{LEARN}/troubleshoot/windows-server/user-profiles-and-logon/turn-on-automatic-logon",
        auto_logon,
    ),
    Rule(
        "wdigest",
        Level.HIGH,
        "WDigest giữ mật khẩu dạng chữ rõ trong bộ nhớ",
        "Kẻ chiếm được máy lấy ngay được mật khẩu của mọi người đang đăng nhập, kể cả Domain "
        "Admin. Thường là dấu vết của một cuộc tấn công vì mặc định đã tắt.",
        "Đặt HKLM\\SYSTEM\\CurrentControlSet\\Control\\SecurityProviders\\WDigest\\"
        "UseLogonCredential = 0. Tìm xem ai đã bật.",
        BASELINE,
        wdigest,
    ),
    Rule(
        "ntlm-cu",
        Level.MEDIUM,
        "Còn nhận LM, NTLM phiên bản 1",
        "Hai kiểu đăng nhập cũ này dễ bị giải ngược ra mật khẩu. Mặc định của Windows là không gửi "
        "nhưng vẫn nhận.",
        "Group Policy, mục Security Options, đặt Network security: LAN Manager authentication "
        "level là Send NTLMv2 responses only. Refuse LM & NTLM. Bật kiểm tra (audit) trước một "
        "tuần để tìm thiết bị cũ còn dùng NTLM 1.",
        "https://learn.microsoft.com/en-gb/windows/security/threat-protection/"
        "security-policy-settings/network-security-lan-manager-authentication-level",
        ntlm,
    ),
    Rule(
        "llmnr",
        Level.MEDIUM,
        "LLMNR đang bật",
        "Kẻ trong mạng giả làm máy chủ khi người dùng gõ sai tên, lấy được mã băm mật khẩu.",
        "Group Policy: Computer Configuration > Policies > Administrative Templates > Network > "
        "DNS Client, bật Turn off multicast name resolution.",
        BASELINE,
        llmnr,
    ),
    Rule(
        "spooler-dc",
        Level.HIGH,
        "Print Spooler chạy trên Domain Controller",
        "Dịch vụ in từng có lỗ hổng chiếm quyền Domain Admin. DC không cần in.",
        "Trên DC, mở Services, mục Print Spooler đặt Startup type là Disabled rồi bấm Stop. DC "
        "đang kiêm máy chủ in thì chuyển vai trò in sang máy khác trước.",
        f"{LEARN}/defender-for-identity/security-posture-assessments/identity-infrastructure",
        spooler,
    ),
    Rule(
        "tls-cu",
        Level.MEDIUM,
        "Còn nhận TLS 1.0, TLS 1.1",
        "Hai phiên bản này có điểm yếu đã biết, hãng đã ngừng dùng.",
        "Trong HKLM\\SYSTEM\\CurrentControlSet\\Control\\SecurityProviders\\SCHANNEL\\Protocols "
        "tạo TLS 1.0\\Server, TLS 1.1\\Server, mỗi khoá đặt Enabled = 0. Thử với phần mềm kế toán, "
        "SQL Server đời cũ trước. Khởi động lại mới có hiệu lực.",
        f"{LEARN}/windows/win32/secauthn/tls-10-11-deprecation-in-windows",
        old_tls,
    ),
]
