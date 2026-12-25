"""Các mục trên menu. Menu máy tính, trang Thêm trên điện thoại cùng lấy ở đây."""

from django.urls import reverse

# (mã, tên nhóm, hình, [(tên địa chỉ, hình, chữ, các địa chỉ khác cũng thuộc mục này)])
GROUPS = [
    (
        "giam-sat",
        "Giám sát",
        "overview",
        [
            ("tong-quan", "overview", "Tổng quan", ("home",)),
            ("su-co", "incident", "Sự cố", ()),
            ("nhat-ky", "syslog", "Nhật ký thiết bị", ()),
        ],
    ),
    (
        "cong-viec",
        "Công việc",
        "work",
        [
            ("hom-nay", "today", "Hôm nay", ()),
            ("viec-danh-sach", "work", "Công việc", ()),
            ("ke-hoach", "plan", "Kế hoạch", ()),
            ("quy-trinh", "sop", "Quy trình", ()),
            ("bao-cao", "report", "Báo cáo", ()),
            ("het-han", "expiry", "Ngày hết hạn", ()),
        ],
    ),
    (
        "ha-tang",
        "Hạ tầng",
        "rack",
        [
            ("thiet-bi", "server", "Thiết bị", ("dia-diem",)),
            ("so-do", "topology", "Sơ đồ mạng", ()),
            ("tu-rack", "rack", "Tủ rack", ()),
            ("ip", "ip", "IP, VLAN", ()),
            ("ket-noi", "session", "Phiên kết nối", ()),
            ("kho", "stock", "Kho vật tư", ("ban-giao",)),
        ],
    ),
    (
        "thay-doi",
        "Thay đổi, backup",
        "change",
        [
            ("thay-doi", "change", "Phiếu thay đổi", ()),
            ("nhat-ky-thay-doi", "history", "Nhật ký thay đổi", ()),
            ("backup-thiet-bi", "backupnet", "Backup thiết bị", ()),
            ("backup", "backupsrv", "Backup máy chủ", ()),
        ],
    ),
    (
        "an-toan",
        "An toàn",
        "security",
        [
            ("bao-mat", "security", "Bảo mật", ()),
            ("chay-lenh", "run", "Chạy lệnh", ()),
        ],
    ),
    (
        "tro-ly",
        "Trợ lý",
        "chat",
        [
            ("tro-chuyen", "chat", "Trò chuyện", ("hoi-ai",)),
            ("second-brain", "brain", "Second Brain", ()),
        ],
    ),
]
# Nhóm mở sẵn khi người dùng chưa bấm gì. Đủ chỗ trên màn hình 1080.
OPEN_AT_FIRST = "giam-sat.cong-viec.ha-tang"


def inside(path, name):
    """Trang đang mở là trang này hoặc nằm bên trong nó."""
    url = reverse(name)
    return path == url or (url != "/" and path.startswith(f"{url}/"))


def groups(path, opened=OPEN_AT_FIRST):
    """opened là các mã nhóm đang mở, nối bằng dấu chấm. Nhóm chứa trang đang xem luôn mở."""
    opened = opened.split(".")
    rows = []
    for key, title, icon, items in GROUPS:
        links = [
            {
                "name": name,
                "url": reverse(name),
                "icon": image,
                "label": label,
                "current": any(inside(path, item) for item in (name, *others)),
            }
            for name, image, label, others in items
        ]
        current = any(link["current"] for link in links)
        rows.append(
            {
                "key": key,
                "title": title,
                "icon": icon,
                "links": links,
                "current": current,
                "open": current or key in opened,
            }
        )
    return rows
