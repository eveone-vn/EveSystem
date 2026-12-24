"""Hướng dẫn khôi phục từng hãng. Dùng cho trang Khôi phục, file ĐỌC TRƯỚC trong bản cứu hộ.

Chỉ MikroTik đã thử nạp lại thật. Các hãng khác viết theo tài liệu của hãng.
"""

from connect.models import DeviceAccount

Platform = DeviceAccount.Platform
CONSOLE = "Cắm dây console hoặc có đường vào dự phòng trước khi làm, đề phòng mất kết nối."
# {file}: tên file cấu hình, {backup}: tên file khôi phục nguyên thiết bị.
STEPS = {
    Platform.MIKROTIK: [
        "Thiết bị phải cùng model, cùng bản RouterOS ghi ở trên. Khác bản thì cài đúng bản đó.",
        "Mở Winbox, vào Files, kéo file {backup} vào.",
        "Chọn file vừa kéo, bấm Restore, nhập mật khẩu mở file. Thiết bị tự khởi động lại.",
        "Đăng nhập lại, xem Interfaces, IP > Routes, IP > Firewall đã đúng chưa.",
        "Thiết bị khác model thì không dùng .backup. Mở {file} bằng Notepad, chép từng phần "
        "vào New Terminal, sửa tên cổng cho đúng.",
    ],
    Platform.FORTIGATE: [
        "Thiết bị phải cùng model, cùng bản FortiOS ghi ở trên.",
        CONSOLE,
        "Vào Web GUI bằng tài khoản super_admin. Bấm tên tài khoản ở góc trên bên phải.",
        "Chọn Configuration > Restore, chọn Local PC, chọn file {backup}, bấm OK.",
        "Thiết bị khởi động lại, mất mạng vài phút. Xem lại Policy, VPN, đường ra Internet.",
    ],
    Platform.CISCO_IOS: [
        CONSOLE,
        "Đặt file {file} lên máy chủ TFTP hoặc SCP mà switch tới được.",
        "Chép vào flash: copy tftp: flash:khoi-phuc.cfg",
        "Thay cả cấu hình đang chạy: configure replace flash:khoi-phuc.cfg",
        "Kiểm tra xong thì lưu: write memory",
    ],
    Platform.CISCO_SB: [
        CONSOLE,
        "Vào Web GUI, chọn Advanced ở góc trên.",
        "Administration > File Management > File Operations.",
        "Chọn Update File, Destination là Startup Configuration, chọn file {file}, bấm Apply.",
        "Administration > Reboot để switch chạy cấu hình vừa nạp.",
    ],
    Platform.ARUBA_SWITCH: [
        CONSOLE,
        "Đặt file {file} lên máy chủ TFTP mà switch tới được.",
        "Nạp: copy tftp startup-config IP_MAY_CHU {file}",
        "Switch hỏi khởi động lại thì trả lời y. Đăng nhập lại, xem VLAN, trunk.",
    ],
    Platform.ARUBA_CX: [
        CONSOLE,
        "Đặt file {file} lên máy chủ TFTP mà switch tới được.",
        "Nạp: copy tftp://IP_MAY_CHU/{file} startup-config",
        "Chạy boot system để switch khởi động lại bằng cấu hình vừa nạp.",
    ],
    Platform.RUIJIE: [
        CONSOLE,
        "Đặt file {file} lên máy chủ TFTP mà switch tới được.",
        "Nạp: copy tftp://IP_MAY_CHU/{file} startup-config",
        "Chạy reload, không lưu cấu hình đang chạy khi được hỏi.",
    ],
    Platform.LINUX: [
        "File {file} gồm nhiều phần, mỗi phần bắt đầu bằng ### kèm đường dẫn.",
        "Chép nội dung từng phần về đúng đường dẫn, giữ nguyên chủ sở hữu, quyền của file.",
        "Khởi động lại dịch vụ liên quan rồi kiểm tra.",
    ],
}
# Bản chỉ có cấu hình dạng chữ, chưa lấy được file nguyên thiết bị.
TEXT_STEPS = {
    Platform.MIKROTIK: [
        "Bản này không có file .backup nên phải dựng lại từ file chữ. Tên các cổng phải giống cũ.",
        CONSOLE,
        "Mở Winbox, vào Files, kéo file {file} vào.",
        "System > Reset Configuration, chọn No Default Configuration, Run After Reset chọn {file}.",
        "Đăng nhập lại bằng địa chỉ MAC, tài khoản admin. Đặt mật khẩu admin ngay.",
        "Tạo lại người dùng, nạp lại chứng chỉ vì file chữ không có hai phần này.",
    ],
    Platform.FORTIGATE: [
        "Bản này không có file khôi phục nên không nạp bằng Restore được.",
        CONSOLE,
        "Mở {file} bằng Notepad, mỗi phần bắt đầu bằng config, kết thúc bằng end.",
        "Vào Web GUI, mở CLI Console, dán từng phần cần dùng, xem lỗi rồi mới dán phần kế tiếp.",
    ],
}
OTHER = ["Dùng chức năng Restore của chính thiết bị hoặc phần mềm quản lý, chọn file {file}."]
TRIED = (Platform.MIKROTIK,)
TEXT_ENDING = {Platform.MIKROTIK: "rsc", Platform.FORTIGATE: "conf", Platform.LINUX: "txt"}


def ending(copy):
    if copy.file_name and "." in copy.file_name:
        return copy.file_name.rpartition(".")[2]
    return TEXT_ENDING.get(copy.platform, "cfg")


def steps(platform, file, backup=""):
    whole = STEPS.get(platform, OTHER)
    rows = whole if backup else TEXT_STEPS.get(platform, whole)
    return [row.format(file=file, backup=backup) for row in rows]


def is_tried(platform, has_backup):
    return platform in TRIED and has_backup
