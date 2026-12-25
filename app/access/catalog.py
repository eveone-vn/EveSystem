"""Danh sách chức năng, việc rủi ro, quyền ban đầu của các vai trò. Theo bản anh Trung đã duyệt."""

from dataclasses import dataclass

HIDDEN, VIEW, EDIT, DELETE, FULL = range(5)
LEVELS = (
    (HIDDEN, "Không thấy"),
    (VIEW, "Chỉ xem"),
    (EDIT, "Xem, sửa"),
    (DELETE, "Xem, sửa, xoá"),
    (FULL, "Toàn quyền"),
)
DENY, ASK, FREE = range(3)
CHOICES = ((DENY, "Không được"), (ASK, "Phải xin duyệt"), (FREE, "Tự làm"))


@dataclass(frozen=True)
class Part:
    code: str
    name: str
    edits: str
    full: str
    top: int = FULL
    # Dùng chung mọi chi nhánh, không đặt quyền riêng theo chi nhánh.
    is_shared: bool = False


GROUPS = (
    (
        "Giám sát",
        (
            Part("tq", "Tổng quan", "sắp xếp khối của mình", "đổi bố cục mặc định"),
            Part("sc", "Sự cố, cảnh báo", "nhận xử lý, ghi chú", "chọn lưu lượng bình thường"),
            Part("nk", "Nhật ký thiết bị", "lưu bộ lọc", "xem nguồn gửi nhật ký"),
            Part("mh", "Màn hình giám sát", "xếp khối", "cấp tài khoản cho màn hình lớn"),
        ),
    ),
    (
        "Công việc",
        (
            Part("cv", "Hôm nay, công việc", "ghi việc, cập nhật việc", "sửa việc của người khác"),
            Part("gc", "Bàn giao ca", "nhận ca, ghi bàn giao", "thu hồi bàn giao"),
            Part("kh", "Kế hoạch", "lập, sửa kế hoạch", "dừng, chạy lại kế hoạch"),
            Part("qt", "Quy trình", "viết, sửa quy trình", "ban hành quy trình", FULL, True),
            Part("bc", "Báo cáo", "ghi nhận xét", "gửi báo cáo, sửa mẫu"),
            Part("hh", "Ngày hết hạn", "thêm, gia hạn", "ngừng theo dõi"),
        ),
    ),
    (
        "Hạ tầng",
        (
            Part("tb", "Thiết bị", "khai báo, sửa thông tin", "bật, tắt giám sát"),
            Part("cs", "Cổng switch", "ghi mô tả cổng", "đổi ngưỡng cổng"),
            Part("sd", "Sơ đồ mạng", "vẽ, sửa đường nối", "đổi sơ đồ chung"),
            Part("tr", "Tủ rack", "xếp thiết bị vào tủ", "lập tủ mới, bỏ tủ"),
            Part("ip", "IP, VLAN", "cấp IP, sửa ghi chú", "tạo dải IP, tạo VLAN"),
            Part("kn", "Kết nối thiết bị", "mở SSH, RDP, Winbox, Web GUI", "ngắt phiên người khác"),
            Part("vt", "Kho vật tư, bàn giao", "nhập, xuất, lập biên bản", "kiểm kê"),
        ),
    ),
    (
        "Thay đổi, backup",
        (
            Part("td", "Phiếu thay đổi", "lập phiếu, ghi kết quả", "duyệt phiếu"),
            Part("nt", "Nhật ký thay đổi", "", "", VIEW),
            Part("bt", "Backup thiết bị", "chạy backup, so cấu hình", "đổi lịch, nơi chép"),
            Part("bm", "Backup máy chủ", "ghi kết quả kiểm tra", "đổi nguồn"),
        ),
    ),
    (
        "An toàn",
        (
            Part("at", "Bảo mật, lỗ hổng", "xử lý, đóng phát hiện", "quét, đổi phạm vi quét"),
            Part("cl", "Chạy lệnh", "chạy kịch bản chỉ đọc", "soạn, duyệt kịch bản"),
        ),
    ),
    (
        "Trợ lý",
        (
            Part("tl", "Trò chuyện với AI", "hỏi, tạo cuộc mới", "", FULL, True),
            Part("sb", "Second Brain", "viết, tải tài liệu", "xuất cả kho", FULL, True),
        ),
    ),
    (
        "Cài đặt",
        (
            Part("ng", "Ngưỡng cảnh báo", "đổi ngưỡng", "đưa về mặc định"),
            Part("kg", "Kênh gửi", "đổi người nhận", "đổi hộp thư, khoá bot", FULL, True),
            Part("bi", "Bảo trì", "đặt lịch bảo trì", "dừng lịch của người khác"),
            Part("sn", "Mật khẩu SNMP", "gán bộ mật khẩu", "tạo, thay mật khẩu"),
        ),
    ),
)
PARTS = {part.code: part for _, parts in GROUPS for part in parts}

# mã: (việc, ghi chú)
RISKS = {
    "mk": ("Xem mật khẩu thiết bị", "Mỗi lần xem đều ghi nhật ký"),
    "cl": ("Chạy lệnh làm thay đổi thiết bị", "Lệnh chỉ đọc không tính ở đây"),
    "kp": ("Khôi phục cấu hình, quay về bản cũ", "Có thể làm gián đoạn mạng"),
    "tg": ("Tắt giám sát, tắt cảnh báo", "Tắt rồi thì sự cố không báo"),
    "cf": ("Chép, dán qua phiên RDP, trang quản trị", "Cả hai chiều. Chưa chép được file"),
    "xd": ("Xuất dữ liệu ra file", "Danh sách thiết bị, IP, cấu hình"),
}

# Bấm một ô nhiệm vụ thì các chức năng này được nâng lên mức Xem, sửa.
TASKS = (
    ("Hệ thống mạng", "cs sd tr ip kn tb td bt"),
    ("Máy chủ", "tb tr kn bm td"),
    ("Backup", "bt bm"),
    ("Bảo mật", "nk at cl"),
    ("Kho vật tư", "vt hh"),
    ("Trực ca, giám sát", "tq sc mh cv gc"),
)


def _levels(base, changes):
    found = dict.fromkeys(PARTS, base) | {
        code: int(level) for code, level in (item.split(":") for item in changes.split())
    }
    return {code: min(level, PARTS[code].top) for code, level in found.items()}


def _risks(digits):
    return dict(zip(RISKS, map(int, digits), strict=True))


# (mã, tên, mô tả, mức từng chức năng, việc rủi ro). Super Admin không nằm ở đây vì luôn toàn quyền.
ROLES = (
    (
        "admin",
        "Admin",
        "Quản lý theo chức năng, nhiệm vụ, chi nhánh được giao.",
        _levels(DELETE, "sc:4 cv:4 gc:4 td:4 bt:4 kn:4 nk:2 cl:2 kg:1 sn:2 qt:3 sb:3"),
        _risks("112222"),
    ),
    (
        "helpdesk",
        "IT Helpdesk",
        "Tiếp nhận, giám sát. Chỉ ghi được sự cố, công việc, giao ca, trò chuyện.",
        _levels(VIEW, "sc:2 cv:2 gc:2 tl:2 cl:0 kg:0 sn:0"),
        _risks("010100"),
    ),
    (
        "support",
        "IT Support",
        "Xử lý tại chỗ. Như Helpdesk, thêm kết nối thiết bị, sửa thông tin thiết bị, kho, "
        "lập phiếu thay đổi. Không xoá.",
        _levels(
            VIEW,
            "sc:2 cv:2 gc:2 tl:2 tb:2 cs:2 tr:2 kn:2 vt:2 hh:2 td:2 sb:2 kg:0 sn:0",
        ),
        _risks("011110"),
    ),
    (
        "thuc-tap",
        "Thực tập sinh",
        "Chỉ xem, một số mục không thấy.",
        _levels(
            VIEW,
            "nk:0 mh:0 kh:0 kn:0 ip:0 td:0 nt:0 bt:0 bm:0 at:0 cl:0 tl:0 ng:0 kg:0 bi:0 sn:0",
        ),
        _risks("000000"),
    ),
)
