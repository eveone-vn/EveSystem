"""Câu hỏi tự kiểm tra cho NAS.

Synology, QNAP không có tài khoản quản trị chỉ đọc, nên EveSystem không tự đăng nhập để đọc cài đặt.
Người quản trị mở trang quản lý NAS xem từng mục rồi trả lời.
"""

from security.models import Level

from .base import Rule

SYNOLOGY_TIPS = "https://blog.synology.com/10-security-tips-to-keep-your-data-safe"
QNAP_FAQ = "https://www.qnap.com/en/how-to/faq"
QNAP_TIPS = f"{QNAP_FAQ}/article/how-to-protect-your-qnap-nas-after-it-reaches-end-of-life-eol"
QNAP_INFECTED = "https://www.qnap.com/en/how-to/faq/con_show.php?cid=1061"
QNAP_DOCS = "https://docs.qnap.com/operating-system/qts/5.1.x/en-us"

ADMIN = "Mã độc luôn dò mật khẩu tài khoản admin trước vì NAS nào cũng có sẵn tên này."
GUESS = "Máy trong mạng dò mật khẩu bao nhiêu lần cũng được."
TWO_STEPS = "Lộ mật khẩu quản trị là mất toàn bộ dữ liệu, kể cả bản backup nằm trên NAS."
SHELL = "Vào được SSH, Telnet là chạy được lệnh trên NAS. Telnet còn gửi mật khẩu dạng chữ rõ."
UPDATE = "Các đợt mã độc tống tiền trên NAS đều dùng lỗ hổng đã có bản vá."

SYNOLOGY = [
    Rule(
        "admin-mac-dinh",
        Level.HIGH,
        "Tài khoản admin mặc định còn bật",
        ADMIN,
        "Control Panel > User (DSM 7 là User & Group): tạo tài khoản quản trị tên khác, đăng nhập "
        "thử được rồi mới tắt admin. Kiểm tra Active Backup, máy khác có đang dùng admin không.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "hai-lop",
        Level.HIGH,
        "Tài khoản quản trị chưa bật xác thực 2 lớp",
        TWO_STEPS,
        "Bật 2-step verification cho mọi tài khoản thuộc nhóm administrators.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "chua-cap-nhat",
        Level.HIGH,
        "DSM hoặc package chưa cập nhật",
        UPDATE,
        "Backup cấu hình, sau đó Control Panel > Update & Restore. Mở Package Center, cập nhật các "
        "package. NAS khởi động lại khi cập nhật DSM nên làm ngoài giờ.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "ssh-telnet",
        Level.HIGH,
        "SSH hoặc Telnet đang bật mà không dùng tới",
        SHELL,
        "Control Panel > Terminal & SNMP > Terminal, bỏ chọn cả hai. Chỉ bật khi cần.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "khoa-khi-sai",
        Level.MEDIUM,
        "Chưa bật Auto Block, Account Protection",
        GUESS,
        "Control Panel > Security, bật Auto Block cùng Account Protection. Thêm IP máy quản trị "
        "vào danh sách cho phép để không tự khoá mình.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "tuong-lua",
        Level.MEDIUM,
        "Chưa bật Firewall của DSM",
        "Mọi máy trong mạng, kể cả Wi-Fi khách nếu chưa tách, đều mở được trang quản lý NAS.",
        "Control Panel > Security > Firewall. Tạo luật cho phép mạng quản trị trước, sau đó mới "
        "chặn phần còn lại, nếu không sẽ mất đường vào NAS.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "https",
        Level.MEDIUM,
        "Trang quản lý còn mở bằng HTTP",
        "Mật khẩu quản trị đi qua mạng dạng chữ rõ.",
        "Control Panel > Network > DSM Settings (DSM 7 là Login Portal), bật tự chuyển sang HTTPS.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "mat-khau-yeu",
        Level.MEDIUM,
        "Chưa bắt buộc mật khẩu mạnh",
        "Một người dùng đặt mật khẩu dễ đoán là đủ để mã hoá hết thư mục người đó được ghi.",
        "Control Panel > User > Advanced, bật Apply password strength rules.",
        SYNOLOGY_TIPS,
    ),
    Rule(
        "security-advisor",
        Level.LOW,
        "Chưa đặt lịch chạy Security Advisor",
        "Công cụ có sẵn này tìm mã độc, cài đặt yếu trên NAS, thứ EveSystem không đọc được.",
        "Mở Security Advisor, chạy một lần, xử lý các mục đỏ, sau đó đặt lịch mỗi tuần.",
        SYNOLOGY_TIPS,
    ),
]

QNAP = [
    Rule(
        "mo-ra-internet",
        Level.CRITICAL,
        "NAS mở ra Internet",
        "Mã độc tống tiền quét Internet tìm NAS QNAP rồi mã hoá tự động, không cần ai bấm gì.",
        "myQNAPcloud > Overview > Network Connectivity > Auto Router Configuration, tắt Enable "
        "UPnP Port Forwarding. Xoá luật NAT tới NAS trên router. Cần dùng từ xa thì đi qua VPN.",
        QNAP_TIPS,
    ),
    Rule(
        "admin-mac-dinh",
        Level.HIGH,
        "Tài khoản admin mặc định còn bật",
        ADMIN,
        "Tạo tài khoản quản trị tên khác, đăng nhập thử được rồi mới tắt admin. Kiểm tra lịch "
        "backup, máy khác có đang dùng admin không.",
        QNAP_TIPS,
    ),
    Rule(
        "hai-lop",
        Level.HIGH,
        "Tài khoản quản trị chưa bật xác thực 2 lớp",
        TWO_STEPS,
        "Bật 2-step verification cho mọi tài khoản thuộc nhóm administrators.",
        "https://docs.qnap.com/operating-system/qts/5.2.x/en-us/2-step-verification-E6CF0C20.html",
    ),
    Rule(
        "chua-cap-nhat",
        Level.HIGH,
        "Firmware hoặc ứng dụng chưa cập nhật",
        UPDATE,
        "Backup cấu hình, sau đó Control Panel > System > Firmware Update. Mở App Center, cập nhật "
        "mọi ứng dụng. NAS khởi động lại khi cập nhật firmware nên làm ngoài giờ.",
        QNAP_INFECTED,
    ),
    Rule(
        "dich-vu-thua",
        Level.HIGH,
        "SSH, Telnet, FTP, Web Server đang bật mà không dùng tới",
        SHELL,
        "Control Panel > Network & File Services, tắt từng dịch vụ không dùng.",
        QNAP_TIPS,
    ),
    Rule(
        "ban-sao-ngoai-nas",
        Level.HIGH,
        "Dữ liệu không có bản sao ngoài NAS",
        "Hỏng NAS hoặc bị mã hoá thì snapshot, RAID cùng mất theo.",
        "Giữ 3 bản trên 2 loại thiết bị, 1 bản để nơi khác. Ít nhất một bản không vào được bằng "
        "tài khoản của NAS.",
        QNAP_TIPS,
    ),
    Rule(
        "khoa-khi-sai",
        Level.MEDIUM,
        "Chưa tự khoá IP đăng nhập sai nhiều lần",
        GUESS,
        "Control Panel > System > Security, bật IP Access Protection cùng Account Access "
        "Protection.",
        f"{QNAP_DOCS}/configuring-ip-access-protection-18286EFA.html",
    ),
    Rule(
        "danh-sach-ip",
        Level.MEDIUM,
        "Chưa giới hạn IP được vào NAS",
        "Mọi máy trong mạng, kể cả Wi-Fi khách nếu chưa tách, đều mở được trang quản lý NAS.",
        "Control Panel > System > Security > Allow/Deny List, chọn Only allow connections from the "
        "list. Thêm mạng quản trị vào danh sách trước khi bấm Apply để không mất đường vào NAS.",
        QNAP_TIPS,
    ),
    Rule(
        "ung-dung-la",
        Level.MEDIUM,
        "Có tài khoản hoặc ứng dụng lạ",
        "Tài khoản, ứng dụng không ai nhận là dấu vết NAS đã bị vào.",
        "Xem Control Panel > Privilege > Users, App Center. Xoá thứ không rõ nguồn gốc, đổi mật "
        "khẩu mọi tài khoản quản trị.",
        QNAP_INFECTED,
    ),
    Rule(
        "malware-remover",
        Level.LOW,
        "Chưa cài Malware Remover",
        "Công cụ của hãng tìm mã độc trên NAS, thứ EveSystem không đọc được.",
        "App Center: cài Malware Remover, chạy một lần, sau đó đặt lịch mỗi ngày.",
        QNAP_INFECTED,
    ),
]
MANUAL = {"synology": SYNOLOGY, "qnap": QNAP}
LIMIT = (
    "Kết quả là câu trả lời của người kiểm tra, EveSystem không tự xem được trên NAS. Tên menu có "
    "thể khác một chút theo phiên bản."
)


def maker(device):
    """Hãng NAS ghi trong hồ sơ, hoặc chuỗi rỗng."""
    name = f"{device.vendor} {device.model}".lower()
    return next((vendor for vendor in MANUAL if vendor in name), "")
