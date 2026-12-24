"""Quy tắc cho VMware ESXi 7, 8. Giá trị đọc qua vSphere API, xem configs/servers.py."""

from security.models import Level

from .base import NotUsed, Rule, Unknown, unless

DOCS = "https://techdocs.broadcom.com/us/en/vmware-cis/vsphere/vsphere/8-0/vsphere-security"
GENERAL = f"{DOCS}/securing-esxi-hosts/general-security-recommendations"
OPTIONS = f"{GENERAL}/advanced-system-settings.html"
KB = "https://knowledge.broadcom.com/external/article"
IDLE = 900


def _value(conf, name):
    value = conf.get(name, "khong-doc-duoc")
    if value == "khong-doc-duoc":
        raise Unknown("Tài khoản không đọc được mục này")
    return value


def _number(conf, name):
    value = _value(conf, name)
    if not value.isdigit():
        raise Unknown("Máy trả về giá trị lạ")
    return int(value)


def shell(conf):
    found = []
    for name in ("dich-vu-TSM-SSH", "dich-vu-TSM"):
        if conf.get(name) == "chay":
            found.append(conf.at(name))
        elif conf.get(f"{name}-tu-bat") == "on":
            found.append(conf.at(f"{name}-tu-bat"))
    return found


def lockdown(conf):
    if _value(conf, "quan-ly-boi-vcenter") == "khong":
        raise NotUsed
    return [conf.at("lockdown")] if _value(conf, "lockdown") == "lockdownDisabled" else []


def lock_failures(conf):
    return (
        []
        if 1 <= _number(conf, "Security.AccountLockFailures") <= 5
        else [conf.at("Security.AccountLockFailures")]
    )


def shell_timeout(conf):
    names = ("UserVars.ESXiShellInteractiveTimeOut", "UserVars.ESXiShellTimeOut")
    return [conf.at(name) for name in names if not 1 <= _number(conf, name) <= IDLE]


def slp(conf):
    if "dich-vu-slpd" not in conf.values:
        raise NotUsed
    return [conf.at("dich-vu-slpd")] if conf.get("dich-vu-slpd") == "chay" else []


def remote_log(conf):
    return unless(_value(conf, "Syslog.global.logHost"), "Syslog.global.logHost đang để trống")


def clock(conf):
    if conf.get("dich-vu-ptpd") == "chay":
        return []
    ready = conf.get("dich-vu-ntpd") == "chay" and conf.all("may-chu-gio")
    return unless(ready, "Dịch vụ ntpd không chạy hoặc chưa có máy chủ giờ")


RULES = [
    Rule(
        "ssh-shell",
        Level.HIGH,
        "SSH hoặc ESXi Shell đang bật",
        "Mã độc tống tiền nhắm vào ESXi thường vào bằng SSH rồi mã hoá mọi máy ảo một lượt. Mặc "
        "định của hãng là tắt, chỉ bật lúc xử lý sự cố.",
        "vSphere Client: chọn host > Configure > Services, chọn SSH rồi ESXi Shell, bấm Stop, Edit "
        "Startup Policy chọn Start and stop manually.",
        f"{GENERAL}/ssh-security.html",
        shell,
    ),
    Rule(
        "slp",
        Level.HIGH,
        "Dịch vụ SLP đang chạy",
        "Lỗ hổng của SLP từng bị dùng để mã hoá hàng loạt máy ESXi trên thế giới.",
        "vSphere Client: chọn host > Configure > Services, chọn slpd, bấm Stop, đặt Start and stop "
        "manually. Phần mềm theo dõi phần cứng dùng CIM qua SLP sẽ không tự tìm thấy máy nữa.",
        f"{KB}/318790/how-to-disableenable-the-slp-service-on.html",
        slp,
    ),
    Rule(
        "lockdown",
        Level.MEDIUM,
        "Chưa bật Lockdown Mode",
        "Vào thẳng từng host được thì bỏ qua phân quyền, nhật ký của vCenter.",
        "vSphere Client: chọn host > Configure > Security Profile > Lockdown Mode, chọn Normal, "
        "thêm tài khoản đọc của EveSystem vào Exception Users. Không chọn Strict vì mất vCenter là "
        "không vào được máy.",
        f"{KB}/336894/enabling-or-disabling-lockdown-mode-on-a.html",
        lockdown,
    ),
    Rule(
        "khoa-khi-sai",
        Level.MEDIUM,
        "Không khoá sau nhiều lần đăng nhập sai",
        "Dò mật khẩu root bao nhiêu lần cũng được. Mặc định của hãng là khoá sau 5 lần sai.",
        "Host > Configure > Advanced System Settings, đặt Security.AccountLockFailures = 5, "
        "Security.AccountUnlockTime = 900.",
        OPTIONS,
        lock_failures,
    ),
    Rule(
        "het-phien",
        Level.MEDIUM,
        "Phiên ESXi Shell, SSH không tự thoát",
        "Bật SSH để sửa lỗi rồi quên thì cổng mở mãi. Mặc định của hãng là không giới hạn.",
        "Host > Configure > Advanced System Settings, đặt UserVars.ESXiShellInteractiveTimeOut = "
        "600, UserVars.ESXiShellTimeOut = 600.",
        OPTIONS,
        shell_timeout,
    ),
    Rule(
        "nhat-ky-ra-ngoai",
        Level.MEDIUM,
        "Chưa gửi nhật ký ra máy khác",
        "Host cài trên USB, thẻ SD thì khởi động lại là mất nhật ký. Kẻ tấn công cũng xoá được.",
        "Host > Configure > Advanced System Settings, đặt Syslog.global.logHost dạng "
        "udp://<IP máy nhận>:514, mở syslog trong Firewall của host.",
        f"{DOCS}/securing-esxi-hosts/managing-esxi-log-files/esxi-syslog-options.html",
        remote_log,
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ",
        "Giờ host sai thì nhật ký không đối chiếu được, máy ảo lấy giờ từ host cũng sai, đăng nhập "
        "domain có thể lỗi.",
        "Host > Configure > Time Configuration, thêm NTP, đặt Start and stop with host.",
        f"{DOCS}/security-best-practices-and-scenarios/synchronizing-clocks-on-the-vsphere-network/"
        "synchronize-esx-and-esxi-clocks-with-a-network-time-server.html",
        clock,
    ),
]
