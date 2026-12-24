"""Quy tắc cho máy Linux, lấy Ubuntu Server làm chuẩn.

Đọc từ các file cấu hình SSH, cộng phần tình trạng do configs/devices.py ghi thêm ở cuối.
"""

from security.models import Level

from .base import Rule, Unknown, unless

UBUNTU = "https://ubuntu.com/server/docs"
SECURITY = f"{UBUNTU}/explanation/security/security_suggestions/"
SSH = f"{UBUNTU}/how-to/security/openssh-server/"
UPDATES = f"{UBUNTU}/how-to/software/automatic-updates/"
FIREWALL = f"{UBUNTU}/how-to/security/firewalls/"
USERS = f"{UBUNTU}/how-to/security/user-management/"
MAIN = "/etc/ssh/sshd_config"
EXTRA = "/etc/ssh/sshd_config.d/"


def sshd(conf, name, default):
    """(giá trị, số dòng). OpenSSH dùng giá trị gặp trước, Ubuntu nạp sshd_config.d trước tiên."""
    if MAIN not in conf.files:
        raise Unknown(f"Không đọc được file {MAIN}")
    hidden = [path for path, _ in conf.facts.all("khong-doc-duoc") if path.startswith(EXTRA)]
    order = sorted(path for path in conf.files if path.startswith(EXTRA) and path.endswith(".conf"))
    for path in [*order, MAIN]:
        for number, line in conf.files[path]:
            words = line.replace("=", " ", 1).split()
            if words and words[0].lower() == "match":
                break  # Phần sau chỉ áp cho một nhóm người dùng.
            if len(words) > 1 and words[0].lower() == name:
                if hidden:
                    break
                return words[1].lower(), number
    if hidden:
        raise Unknown(
            f"Tài khoản không đọc được {hidden[0]}, file này có thể ghi khác. Cho đọc bằng lệnh: "
            f"sudo setfacl -m u:<tài khoản đọc>:r {hidden[0]}"
        )
    return default, None


def root_login(conf):
    value, line = sshd(conf, "permitrootlogin", "prohibit-password")
    return [line] if value == "yes" else []


def password_login(conf):
    value, line = sshd(conf, "passwordauthentication", "yes")
    return (
        [line or "Không có dòng PasswordAuthentication no, mặc định là yes"]
        if value == "yes"
        else []
    )


def empty_password(conf):
    value, line = sshd(conf, "permitemptypasswords", "no")
    return [line] if value == "yes" else []


def _fact(conf, name):
    if not (value := conf.facts.get(name)):
        raise Unknown("Tài khoản không đọc được mục này trên máy")
    return value


def firewall(conf):
    on = "co" in (_fact(conf, "tuong-lua-ufw"), conf.facts.get("tuong-lua-khac"))
    return unless(on, "ufw đang tắt, cũng không thấy nftables hoặc firewalld tự chạy")


def updates(conf):
    return [] if _fact(conf, "tu-cap-nhat") == "co" else [conf.facts.at("tu-cap-nhat")]


def clock(conf):
    return [] if _fact(conf, "dong-bo-gio") == "co" else [conf.facts.at("dong-bo-gio")]


def other_root(conf):
    _fact(conf, "tai-khoan-uid-0")
    return [n for name, n in conf.facts.all("tai-khoan-uid-0") if name != "root"]


RULES = [
    Rule(
        "ssh-root",
        Level.HIGH,
        "SSH cho root đăng nhập bằng mật khẩu",
        "Tên root máy nào cũng có nên chỉ cần dò mật khẩu. Vào được là toàn quyền, nhật ký không "
        "biết ai đã làm.",
        "Tạo tài khoản thường có sudo, thử vào được, rồi đặt PermitRootLogin no trong "
        "/etc/ssh/sshd_config. Kiểm tra bằng sudo sshd -t trước khi chạy sudo systemctl restart "
        "ssh. Giữ phiên đang mở tới khi vào lại được.",
        SSH,
        root_login,
    ),
    Rule(
        "ssh-mat-khau",
        Level.MEDIUM,
        "SSH còn cho đăng nhập bằng mật khẩu",
        "Dùng khoá SSH thì không dò được. Còn mật khẩu thì một tài khoản đặt mật khẩu yếu là đủ để "
        "mất máy.",
        "Đưa khoá công khai của mọi người dùng lên máy, thử vào được bằng khoá, rồi đặt "
        "PasswordAuthentication no. Kiểm tra bằng sudo sshd -t rồi mới khởi động lại ssh.",
        SSH,
        password_login,
    ),
    Rule(
        "ssh-rong",
        Level.CRITICAL,
        "SSH cho đăng nhập khi mật khẩu để trống",
        "Tài khoản nào chưa đặt mật khẩu là ai cũng vào được.",
        "Đặt PermitEmptyPasswords no trong /etc/ssh/sshd_config, chạy sudo sshd -t rồi sudo "
        "systemctl restart ssh.",
        SSH,
        empty_password,
    ),
    Rule(
        "tuong-lua",
        Level.MEDIUM,
        "Chưa bật tường lửa trên máy",
        "Mọi dịch vụ chạy trên máy đều lộ ra mạng, kể cả dịch vụ cài thêm mà không để ý.",
        "Cho phép SSH trước để không mất kết nối: sudo ufw allow OpenSSH. Thêm các cổng đang dùng, "
        "rồi sudo ufw enable. Máy chạy Docker thì cổng do Docker mở không đi qua ufw.",
        FIREWALL,
        firewall,
    ),
    Rule(
        "tu-cap-nhat",
        Level.MEDIUM,
        "Không tự cài bản vá bảo mật",
        "Bản vá ra mà không ai nhớ cài thì máy nằm hở cho tới lần bảo trì sau.",
        "Chạy: sudo apt install unattended-upgrades rồi sudo dpkg-reconfigure -plow "
        "unattended-upgrades. Máy quan trọng thì chừa phần mềm chính ở Package-Blacklist.",
        UPDATES,
        updates,
    ),
    Rule(
        "uid-0",
        Level.CRITICAL,
        "Có tài khoản khác root mang quyền root",
        "Tài khoản UID 0 ngoài root thường là cửa sau do kẻ tấn công để lại.",
        "Hỏi người quản trị máy. Không ai nhận thì coi là máy đã bị xâm nhập: ngắt mạng, giữ "
        "nguyên "
        "máy để điều tra, chưa xoá tài khoản vội.",
        USERS,
        other_root,
    ),
    Rule(
        "dong-bo-gio",
        Level.LOW,
        "Chưa đồng bộ giờ",
        "Giờ sai thì nhật ký các máy không đối chiếu được, chứng chỉ, mã đăng nhập hai lớp cũng "
        "lỗi.",
        "Chạy: sudo timedatectl set-ntp true",
        SECURITY,
        clock,
    ),
]
