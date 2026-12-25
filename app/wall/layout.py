"""Lưới 8 cột, 6 hàng: khối nào, cỡ nào, đặt ở đâu là hợp lệ."""

from dataclasses import dataclass

COLUMNS, ROWS = 8, 6
ALERTS = "canh-bao"
# Kích thước lô-gích của khung, giống trong static/css/man-hinh.css.
WIDTH, HEIGHT = 1920, 1080
TOP, EDGE, GAP = 76, 20, 12


@dataclass(frozen=True)
class Kind:
    key: str
    title: str
    icon: str
    group: str
    # Rộng, cao lúc mới thêm, nhỏ nhất, lớn nhất.
    size: tuple
    least: tuple
    most: tuple
    # Bao nhiêu giây tính lại một lần.
    every: int = 5

    @property
    def is_number(self):
        return self.group == NUMBER


NUMBER = "Ô số"
STATE = "Tình trạng chung"
NET = "Internet, lưu lượng"
BASE = "Hạ tầng, backup"
SAFE = "An toàn, thay đổi"


def _number(key, title, icon, every=5, most=(2, 2)):
    return Kind(key, title, icon, NUMBER, (1, 1), (1, 1), most, every)


KINDS = {
    kind.key: kind
    for kind in (
        _number(ALERTS, "Cảnh báo", "incident", most=(1, 1)),
        _number("mang", "Mạng nội bộ", "switch"),
        _number("internet", "Internet, VPN", "internet"),
        _number("toc-do", "Speed test", "speed", 60),
        _number("may-chu", "Máy chủ", "server"),
        _number("luu-tru", "Lưu trữ", "storage", 15),
        _number("backup", "Backup", "backupsrv", 60),
        _number("bao-mat", "Bảo mật", "security", 60),
        Kind("su-co", "Sự cố đang mở", "incident", STATE, (4, 3), (3, 2), (6, 5)),
        Kind("duong", "Đường kết nối", "topology", STATE, (4, 3), (3, 2), (6, 5)),
        Kind("bang-thong", "Băng thông Internet", "internet", NET, (5, 2), (3, 2), (8, 4), 15),
        Kind("ket-noi-24h", "Kết nối 24 giờ qua", "overview", NET, (3, 2), (3, 2), (6, 4), 60),
        Kind("tra-loi", "Thời gian trả lời", "clock", NET, (4, 2), (2, 2), (8, 3), 15),
        Kind("chat-luong", "Chất lượng Internet", "internet", NET, (4, 2), (3, 2), (8, 3), 15),
        Kind("tai", "Tải cao nhất", "cpu", BASE, (4, 2), (3, 2), (6, 3)),
        Kind("dung-luong", "Dung lượng, dự báo", "storage", BASE, (4, 2), (3, 2), (6, 3), 60),
        Kind("backup-7-ngay", "Backup 7 ngày", "backupsrv", BASE, (4, 3), (3, 2), (6, 4), 60),
        Kind("phan-cung", "Phần cứng, môi trường", "temp", BASE, (3, 2), (2, 2), (4, 3), 15),
        Kind("ups", "Bộ lưu điện", "ups", BASE, (3, 2), (2, 1), (4, 3), 15),
        Kind("dhcp", "DHCP", "ip", BASE, (3, 2), (2, 2), (5, 3), 60),
        Kind("ad", "Active Directory", "team", SAFE, (3, 2), (2, 2), (4, 3), 60),
        Kind("can-va", "Bảo mật cần xử lý", "security", SAFE, (2, 2), (2, 2), (5, 4), 60),
        Kind("het-han", "Sắp hết hạn", "expiry", SAFE, (2, 2), (2, 2), (5, 4), 300),
        Kind("thay-doi", "Thay đổi gần đây", "change", SAFE, (3, 2), (2, 2), (5, 4), 15),
    )
}


def _read(text):
    rows = []
    for part in text.split():
        key, _, numbers = part.partition(":")
        x, y, w, h = map(int, numbers.split(","))
        rows.append({"id": key, "x": x, "y": y, "w": w, "h": h})
    return rows


# (mã, tên, bố cục). Màn hình 1 mở đầu bằng mẫu đầu tiên, Màn hình 2 bằng mẫu thứ hai.
PRESETS = [
    (
        "dieu-hanh",
        "Điều hành",
        _read(
            "canh-bao:0,0,1,1 mang:1,0,1,1 internet:2,0,1,1 may-chu:3,0,1,1 luu-tru:4,0,1,1"
            " backup:5,0,1,1 bao-mat:6,0,1,1 toc-do:7,0,1,1 su-co:0,1,4,3"
            " duong:4,1,4,3 bang-thong:0,4,5,2 ket-noi-24h:5,4,3,2"
        ),
    ),
    (
        "ha-tang",
        "Hạ tầng, backup",
        _read(
            "canh-bao:0,0,1,1 may-chu:1,0,1,1 luu-tru:2,0,1,1 backup:3,0,1,1 tra-loi:4,0,4,2"
            " tai:0,1,4,2 dung-luong:4,2,4,2 backup-7-ngay:0,3,4,3 can-va:4,4,2,2 het-han:6,4,2,2"
        ),
    ),
    (
        "internet",
        "Internet",
        _read(
            "canh-bao:0,0,1,1 internet:1,0,1,1 toc-do:2,0,1,1 mang:3,0,1,1 duong:4,0,4,3"
            " bang-thong:0,1,4,3 chat-luong:0,4,4,2 ket-noi-24h:4,3,4,3"
        ),
    ),
    ("trong", "Bắt đầu từ trống", _read("canh-bao:0,0,1,1")),
]


class BadLayout(ValueError):
    """Bố cục gửi lên không dùng được."""


def _touch(a, b):
    across = a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
    return across and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def clean(rows):
    """Bố cục đã kiểm tra, chỉ còn đúng năm trường. Không hợp lệ thì báo BadLayout.

    Máy chủ kiểm tra lại từ đầu, không dựa vào phần kéo thả trên trình duyệt.
    """
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(KINDS):
        raise BadLayout("Bố cục trống hoặc quá nhiều khối")
    found = []
    for row in rows:
        if not isinstance(row, dict) or row.get("id") not in KINDS:
            raise BadLayout("Có khối EveSystem không biết")
        one = {"id": row["id"]} | {name: row.get(name) for name in "xywh"}
        if not all(type(one[name]) is int for name in "xywh"):
            raise BadLayout("Vị trí khối phải là số nguyên")
        kind = KINDS[one["id"]]
        if not (
            kind.least[0] <= one["w"] <= kind.most[0] and kind.least[1] <= one["h"] <= kind.most[1]
        ):
            raise BadLayout(f"Khối {kind.title} có cỡ không cho phép")
        if (
            one["x"] < 0
            or one["y"] < 0
            or one["x"] + one["w"] > COLUMNS
            or one["y"] + one["h"] > ROWS
        ):
            raise BadLayout(f"Khối {kind.title} nằm ngoài khung")
        for other in found:
            if other["id"] == one["id"]:
                raise BadLayout(f"Khối {kind.title} có hai lần")
            if _touch(other, one):
                raise BadLayout(f"Khối {kind.title} đè lên {KINDS[other['id']].title}")
        found.append(one)
    if not any(row["id"] == ALERTS and row["x"] == row["y"] == 0 for row in found):
        raise BadLayout("Ô Cảnh báo phải nằm ở góc trên bên trái")
    return found


def pixels(w, h):
    """Khối rộng, cao bao nhiêu điểm ảnh trong khung 1920 x 1080."""
    column = (WIDTH - 2 * EDGE - GAP * (COLUMNS - 1)) / COLUMNS
    row = (HEIGHT - TOP - EDGE - GAP * (ROWS - 1)) / ROWS
    return round(w * column + (w - 1) * GAP), round(h * row + (h - 1) * GAP)


def boxes(rows):
    """Hình thu nhỏ của bố cục, mỗi ô lưới rộng 200, cao 150."""
    return [
        {
            "is_alert": row["id"] == ALERTS,
            "x": row["x"] * 200 + 6,
            "y": row["y"] * 150 + 6,
            "w": row["w"] * 200 - 12,
            "h": row["h"] * 150 - 12,
        }
        for row in rows
        if row["id"] in KINDS
    ]
