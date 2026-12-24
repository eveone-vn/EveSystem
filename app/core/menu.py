"""Các mục trên menu. Menu máy tính, trang Thêm trên điện thoại cùng lấy ở đây."""

from django.urls import reverse

# (tên nhóm, [(tên địa chỉ, hình, chữ, các địa chỉ khác cũng thuộc mục này)])
GROUPS = [
    (
        "",
        [
            ("home", "today", "Hôm nay", ()),
            ("tong-quan", "dash", "Tổng quan", ()),
            ("su-co", "bell", "Sự cố", ()),
        ],
    ),
    (
        "Vận hành",
        [
            ("viec-danh-sach", "work", "Công việc", ()),
            ("ke-hoach", "maintenance", "Kế hoạch", ()),
            ("quy-trinh", "sop", "Quy trình", ()),
            ("bao-cao", "report", "Báo cáo", ()),
        ],
    ),
    (
        "Hạ tầng",
        [
            ("thiet-bi", "device", "Thiết bị", ("dia-diem", "tu-rack")),
            ("ket-noi", "term", "Phiên kết nối", ()),
            ("so-do", "map", "Sơ đồ", ()),
            ("ip", "ip", "IP, VLAN", ()),
            ("thay-doi", "change", "Phiếu thay đổi", ()),
            ("nhat-ky-thay-doi", "sop", "Nhật ký thay đổi", ()),
            ("kho", "box", "Kho vật tư", ("ban-giao",)),
            ("backup-thiet-bi", "backup", "Backup thiết bị", ()),
            ("backup", "backup", "Backup máy chủ", ()),
            ("nhat-ky", "sop", "Nhật ký thiết bị", ()),
            ("het-han", "expiry", "Ngày hết hạn", ()),
        ],
    ),
    (
        "Trợ lý, an toàn",
        [
            ("tro-chuyen", "ai", "Trò chuyện", ("hoi-ai",)),
            ("second-brain", "brain", "Second Brain", ()),
            ("chay-lenh", "run", "Chạy lệnh", ()),
            ("bao-mat", "shield", "Bảo mật", ()),
        ],
    ),
]


def inside(path, name):
    """Trang đang mở là trang này hoặc nằm bên trong nó."""
    url = reverse(name)
    return path == url or (url != "/" and path.startswith(f"{url}/"))


def groups(path):
    return [
        {
            "title": title,
            "items": [
                {
                    "name": name,
                    "url": reverse(name),
                    "icon": icon,
                    "label": label,
                    "current": any(inside(path, item) for item in (name, *others)),
                }
                for name, icon, label, others in items
            ],
        }
        for title, items in GROUPS
    ]
