"""Các mục trên menu. Menu máy tính, trang Thêm trên điện thoại cùng lấy ở đây."""

from functools import cache

from django.urls import reverse

from accounts.roles import can_open

# (mã, tên nhóm, hình, [(tên địa chỉ, hình, chữ, các địa chỉ khác cũng thuộc mục này)])
GROUPS = [
    (
        "giam-sat",
        "Giám sát",
        "overview",
        [
            ("tong-quan", "overview", "Tổng quan", ("home",)),
            ("su-co", "incident", "Sự cố", ()),
            ("internet", "internet", "Internet", ()),
            ("nhat-ky", "syslog", "Nhật ký thiết bị", ()),
            ("man-hinh-ds", "wall", "Màn hình giám sát", ()),
        ],
    ),
    (
        "cong-viec",
        "Công việc",
        "work",
        [
            ("hom-nay", "today", "Hôm nay", ()),
            ("giao-ca", "handover", "Bàn giao ca", ()),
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
            ("cong-switch", "switch", "Cổng switch", ()),
            ("so-do", "topology", "Sơ đồ mạng", ()),
            ("so-do-rack", "rack", "Tủ rack", ("tu-rack",)),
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
            ("hoi-ai-ket-noi", "model", "Kết nối Model AI", ()),
            ("kiem-tra-tro-chuyen", "eye", "Kiểm tra trò chuyện", ("tro-chuyen-thung-rac",)),
        ],
    ),
]
# Cài đặt là cột riêng ở bên trái các trang Cài đặt: (tên nhóm, [(tên địa chỉ, hình, chữ)])
SETTINGS = [
    (
        "",
        [
            ("gioi-thieu", "info", "Giới thiệu"),
            ("giao-dien", "palette", "Hiển thị"),
            ("robot-cai-dat", "chat", "Trợ lý Eve"),
        ],
    ),
    (
        "Nhân sự",
        [
            ("nhan-su", "team", "Nhân sự, phân quyền"),
            ("cho-duyet", "check", "Chờ duyệt"),
        ],
    ),
    (
        "Cảnh báo",
        [
            ("nguong", "filter", "Ngưỡng cảnh báo"),
            ("kenh-gui", "send", "Kênh gửi"),
            ("bao-tri", "maintenance", "Bảo trì"),
        ],
    ),
    (
        "Hệ thống",
        [
            ("snmp", "vault", "Mật khẩu SNMP"),
            ("cai-dat-ket-noi", "session", "Kết nối thiết bị"),
            ("sao-luu", "backupsrv", "Sao lưu"),
            ("mau-bao-cao", "report", "Mẫu báo cáo"),
            ("kiem-toan", "history", "Nhật ký kiểm toán"),
        ],
    ),
    ("", [("cai-dat", "security", "Tài khoản, bảo mật")]),
]
# Mục ở cột trái gồm nhiều trang
BELONGS = {"nhan-su": ("nhan-su", "vai-tro", "chi-nhanh")}
# Nhóm mở sẵn khi người dùng chưa bấm gì. Đủ chỗ trên màn hình 1080.
OPEN_AT_FIRST = "giam-sat.cong-viec.ha-tang"


def inside(path, name):
    """Trang đang mở là trang này hoặc nằm bên trong nó."""
    url = _address(name)
    return path == url or (url != "/" and path.startswith(f"{url}/"))


@cache
def _address(name):
    """Menu có ở mọi trang, tìm địa chỉ một lần là đủ."""
    return reverse(name)


def _best(path):
    """Địa chỉ dài nhất khớp với trang đang mở: Tủ rack nằm trong /so-do nhưng là mục riêng."""
    names = [name for *_, items in GROUPS for item in items for name in (item[0], *item[3])]
    return max(
        (name for name in names if inside(path, name)), key=lambda n: len(_address(n)), default=""
    )


def in_settings(path):
    """Màn hình giám sát có mục riêng trên menu nên không tính là đang ở Cài đặt."""
    return inside(path, "cai-dat") and not _best(path)


def settings_groups(path, user):
    """Các nhóm ở cột trái trang Cài đặt, mục người dùng không mở được thì bỏ."""
    rows = []
    for title, items in SETTINGS:
        links = [
            {
                "url": _address(name),
                "icon": image,
                "label": label,
                "current": path == _address(name)
                or any(inside(path, page) for page in BELONGS.get(name, ())),
            }
            for name, image, label in items
            if can_open(user, _address(name))
        ]
        if links:
            rows.append({"title": title, "links": links})
    return rows


def groups(path, user, opened=OPEN_AT_FIRST):
    """opened là các mã nhóm đang mở, nối bằng dấu chấm. Nhóm chứa trang đang xem luôn mở.

    Mục người dùng không mở được thì bỏ.
    """
    opened = opened.split(".")
    best, rows = _best(path), []
    for key, title, icon, items in GROUPS:
        links = [
            {
                "name": name,
                "url": _address(name),
                "icon": image,
                "label": label,
                "current": best in (name, *others),
            }
            for name, image, label, others in items
            if can_open(user, _address(name))
        ]
        if not links:
            continue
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
