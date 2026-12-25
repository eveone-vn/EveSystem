"""Trang Tổng quan: mỗi trang là một danh sách ô, mỗi ô có loại, vị trí, kích thước.

Lưới 12 cột. Vị trí x, y, kích thước w, h tính theo ô lưới.
"""

import json
from dataclasses import dataclass

from django.db.models import Count

from inventory.models import Device

from . import charts
from .models import Dashboard, Monitor

COLUMNS = 12
MAX_WIDGETS = 40
MAX_ROWS = 400
DEVICE_CHART = "chart"
GATEWAY = "gateway"


@dataclass(frozen=True)
class Kind:
    key: str
    title: str
    help: str
    w: int = 4
    h: int = 4
    least_w: int = 3
    least_h: int = 3
    # Liên kết ở góc trên của khối: (chữ, tên địa chỉ).
    link: tuple = ()


KINDS = {
    kind.key: kind
    for kind in (
        Kind(
            "queue",
            "Cần xử lý",
            "Sự cố đang mở, nhận xử lý ngay tại chỗ",
            w=7,
            least_w=4,
            link=("Mở trang Sự cố", "su-co"),
        ),
        Kind(
            "path",
            "Đường kết nối",
            "Internet, tường lửa, core switch, từng nhánh, VPN",
            w=5,
            least_w=4,
            link=("Mở sơ đồ", "so-do"),
        ),
        Kind(GATEWAY, "Băng thông Internet", "Lưu lượng, thời gian trả lời của cửa ngõ", w=7, h=5),
        Kind("day", "Kết nối 24 giờ", "Từng địa điểm, đường Internet, VPN", w=5, least_w=4),
        Kind("load", "Tải cao nhất", "CPU, RAM của các thiết bị nặng nhất"),
        Kind("disks", "Dung lượng, dự báo đầy", "4 ổ đĩa, datastore, volume dùng nhiều nhất"),
        Kind("hardware", "Phần cứng, môi trường", "Nhiệt độ, ổ cứng, RAID, nguồn, quạt"),
        Kind(
            "week",
            "Backup 7 ngày",
            "Kết quả từng job trên NAS, cấu hình thiết bị",
            w=5,
            least_w=4,
            link=("Mở Backup", "backup"),
        ),
        Kind(
            "changes",
            "Thay đổi gần đây",
            "Phiếu sắp làm, cấu hình vừa bị đổi",
            link=("Mở nhật ký", "nhat-ky-thay-doi"),
        ),
        Kind(
            "todo",
            "Việc của tôi",
            "Việc quá hạn, tới hạn hôm nay",
            w=3,
            link=("Hôm nay", "hom-nay"),
        ),
        Kind(
            "logs",
            "Nhật ký theo giờ",
            "Dòng cảnh báo, lỗi các thiết bị gửi về",
            link=("Mở nhật ký", "nhat-ky"),
        ),
        Kind(
            "security",
            "Bảo mật",
            "Phát hiện theo mức, đăng nhập sai",
            link=("Mở Bảo mật", "bao-mat"),
        ),
        Kind(
            "expiry",
            "Sắp hết hạn",
            "Bảo hành, SSL, tên miền, bản quyền trong 60 ngày",
            link=("Xem tất cả", "het-han"),
        ),
        Kind("places", "Theo địa điểm", "Bao nhiêu thiết bị đang kết nối", w=5),
        Kind("cpu", "CPU cao nhất", "5 thiết bị có CPU cao nhất"),
        Kind("ram", "RAM cao nhất", "5 thiết bị có RAM cao nhất"),
        Kind(DEVICE_CHART, "Biểu đồ của một thiết bị", "CPU, RAM, băng thông, ổ đĩa", w=6),
    )
}


@dataclass(frozen=True)
class Preset:
    """Bố cục mẫu. Tạo xong là trang riêng của người đó, sửa thoải mái."""

    key: str
    name: str
    help: str
    # (loại, x, y, w, h)
    widgets: tuple


PRESETS = {
    preset.key: preset
    for preset in (
        Preset(
            "dieu-hanh",
            "Bàn điều hành",
            "Đủ mọi mảng, cho người trực toàn hệ thống",
            (
                ("queue", 0, 0, 7, 5),
                ("path", 7, 0, 5, 5),
                (GATEWAY, 0, 5, 7, 5),
                ("day", 7, 5, 5, 5),
                ("load", 0, 10, 4, 4),
                ("disks", 4, 10, 4, 4),
                ("hardware", 8, 10, 4, 4),
                ("week", 0, 14, 5, 4),
                ("changes", 5, 14, 4, 4),
                ("todo", 9, 14, 3, 4),
                ("logs", 0, 18, 4, 4),
                ("security", 4, 18, 4, 4),
                ("expiry", 8, 18, 4, 4),
            ),
        ),
        Preset(
            "so-do",
            "Theo sơ đồ",
            "Sơ đồ đường kết nối ở giữa, nhìn ra ngay hỏng đoạn nào",
            (
                ("path", 0, 0, 8, 6),
                ("queue", 8, 0, 4, 6),
                (GATEWAY, 0, 6, 8, 5),
                ("day", 8, 6, 4, 5),
            ),
        ),
        Preset(
            "mang",
            "Quản trị mạng",
            "Đường truyền, VPN, tải thiết bị mạng, thay đổi cấu hình",
            (
                ("queue", 0, 0, 7, 5),
                ("path", 7, 0, 5, 5),
                (GATEWAY, 0, 5, 7, 5),
                ("day", 7, 5, 5, 5),
                ("load", 0, 10, 4, 4),
                ("changes", 4, 10, 4, 4),
                ("logs", 8, 10, 4, 4),
            ),
        ),
        Preset(
            "may-chu",
            "Quản trị máy chủ",
            "Máy chủ, máy ảo, dung lượng, phần cứng, backup",
            (
                ("queue", 0, 0, 7, 5),
                ("load", 7, 0, 5, 5),
                ("disks", 0, 5, 4, 4),
                ("hardware", 4, 5, 4, 4),
                ("expiry", 8, 5, 4, 4),
                ("week", 0, 9, 7, 4),
                ("logs", 7, 9, 5, 4),
            ),
        ),
        Preset(
            "helpdesk",
            "Trực helpdesk",
            "Sự cố, việc tới hạn, địa điểm nào đang lỗi",
            (
                ("queue", 0, 0, 7, 5),
                ("todo", 7, 0, 5, 5),
                ("places", 0, 5, 7, 4),
                ("day", 7, 5, 5, 4),
                ("expiry", 0, 9, 7, 4),
                ("changes", 7, 9, 5, 4),
            ),
        ),
        Preset(
            "bao-mat",
            "Bảo mật",
            "Phát hiện, nhật ký, thay đổi chưa rõ lý do",
            (
                ("security", 0, 0, 4, 5),
                ("logs", 4, 0, 4, 5),
                ("changes", 8, 0, 4, 5),
                ("queue", 0, 5, 7, 5),
                ("expiry", 7, 5, 5, 5),
            ),
        ),
    )
}
# Trang có sẵn khi mở lần đầu.
FIRST = ("dieu-hanh", "so-do")


def widgets_of(preset):
    return [
        {"id": number, "kind": kind, "x": x, "y": y, "w": w, "h": h}
        for number, (kind, x, y, w, h) in enumerate(preset.widgets, 1)
    ]


def of_user(user):
    """Các trang của tài khoản. Mở lần đầu thì tạo sẵn các trang trong FIRST."""
    found = list(Dashboard.objects.filter(owner=user))
    if found:
        return found
    for position, key in enumerate(FIRST):
        preset = PRESETS[key]
        Dashboard.objects.get_or_create(
            owner=user,
            name=preset.name,
            defaults={"widgets": widgets_of(preset), "position": position},
        )
    return list(Dashboard.objects.filter(owner=user))


def _is_even(top, high, widgets):
    """Cả hàng cao bằng nhau, không khối nào của hàng khác lấn vào."""
    return all(
        (item["y"], item["h"]) == (top, high)
        or item["y"] + item["h"] <= top
        or item["y"] >= top + high
        for item in widgets
    )


def _flow(items, top, high):
    """Xếp các khối cao bằng nhau từ trái sang, hàng nào cũng giãn cho đủ 12 cột."""
    rows, room = [[]], COLUMNS
    for item in items:
        if item["w"] > room:
            rows.append([])
            room = COLUMNS
        rows[-1].append(item)
        room -= item["w"]
    if len(rows) > 1 and len(rows[-1]) == 1 and len(rows[-2]) > 2:
        # Đừng để một khối nhỏ nằm trơ trọi, kéo hết cả hàng cuối.
        rows[-1].insert(0, rows[-2].pop())
    ready = []
    for index, row in enumerate(rows):
        free, x = COLUMNS - sum(item["w"] for item in row), 0
        for place, item in enumerate(row):
            wide = item["w"] + free // len(row) + (place < free % len(row))
            ready.append(item | {"x": x, "y": top + index * high, "w": wide})
            x += wide
    return ready, len(rows) * high


def without(widgets, kinds):
    """Bỏ các khối chưa có gì để hiện, khối còn lại dồn vào lấp chỗ trống."""
    kept = [item for item in widgets if item["kind"] not in kinds]
    if len(kept) == len(widgets):
        return widgets
    bands = sorted({(item["y"], item["h"]) for item in widgets})
    ready, up, place = [], 0, 0
    while place < len(bands):
        top, high = bands[place]
        # Các hàng liền nhau, cao bằng nhau thì xếp chung một lượt.
        until = place + 1
        if even := _is_even(top, high, widgets):
            while until < len(bands) and bands[until] == (bands[until - 1][0] + high, high):
                until += 1
        inside = bands[place:until]
        place = until
        here = [item for item in kept if (item["y"], item["h"]) in inside]
        lacks = len(here) < sum((item["y"], item["h"]) in inside for item in widgets)
        if not even or not lacks:
            ready += [item | {"y": item["y"] - up} for item in here]
            continue
        here.sort(key=lambda item: (item["y"], item["x"]))
        placed, used = _flow(here, top - up, high) if here else ([], 0)
        ready += placed
        up += len(inside) * high - used
    return ready


def shown(dashboard):
    """Các ô đang hiện, xếp theo thứ tự đọc. Điện thoại xếp một cột theo đúng thứ tự này."""
    rows = [item for item in dashboard.widgets if not item.get("hidden")]
    return sorted(rows, key=lambda item: (item["y"], item["x"]))


def hidden(dashboard):
    return [item for item in dashboard.widgets if item.get("hidden")]


def find(dashboard, number):
    return next((item for item in dashboard.widgets if item["id"] == number), None)


def decorate(widgets, site=None):
    """Thêm tiêu đề, thiết bị, biểu đồ để đưa ra trang."""
    devices = Device.objects.select_related("site").in_bulk(
        {item["device"] for item in widgets if item.get("device")}
    )
    gateway = None
    if any(item["kind"] == GATEWAY for item in widgets):
        found = Monitor.objects.running().filter(is_gateway=True)
        row = (
            (found.filter(device__site=site) if site else found)
            .select_related("device__site")
            # Địa điểm có nhiều thiết bị nhất thường là trụ sở.
            .annotate(size=Count("device__site__devices"))
            .order_by("-size", "device__site__name")
            .first()
        )
        gateway = row.device if row else None
    ready = []
    for item in widgets:
        kind = KINDS[item["kind"]]
        device, chart, title = devices.get(item.get("device")), None, kind.title
        latency = None
        if kind.key == GATEWAY:
            device, chart = gateway, charts.CHARTS["port"]
            latency = charts.CHARTS["latency"] if item["h"] >= 5 else None
            title = f"{kind.title}, {device.site.name}" if device else kind.title
        elif kind.key == DEVICE_CHART:
            chart = charts.CHARTS[item["chart"]]
            title = f"{chart.title}, {device.name}" if device else chart.title
            if chart.by and item.get("item"):
                title += f", {charts.readable(item['item'])}"
        more = {"title": title, "device": device, "chart": chart, "latency": latency}
        ready.append(item | more | {"about": kind})
    return ready


def add(dashboard, kind, device=None, chart="", item=""):
    """Thêm một ô xuống cuối trang."""
    about = KINDS[kind]
    new = {
        "id": max((w["id"] for w in dashboard.widgets), default=0) + 1,
        "kind": kind,
        "x": 0,
        "y": max((w["y"] + w["h"] for w in shown(dashboard)), default=0),
        "w": about.w,
        "h": about.h,
    }
    if kind == DEVICE_CHART:
        new |= {"device": device.pk, "chart": chart, "item": item}
    dashboard.widgets = [*dashboard.widgets, new]
    return new


def arrange(dashboard, text):
    """Ghi vị trí mới do trình duyệt gửi lên. Dữ liệu sai thì trả về False, không đổi gì."""
    try:
        rows = {int(row["id"]): row for row in json.loads(text)}
        ready = []
        for old in dashboard.widgets:
            row = rows.pop(old["id"])
            kind = KINDS[old["kind"]]
            place = {name: int(row[name]) for name in ("x", "y", "w", "h")}
            fits = (
                0 <= place["x"]
                and kind.least_w <= place["w"]
                and place["x"] + place["w"] <= COLUMNS
                and 0 <= place["y"] <= MAX_ROWS
                and kind.least_h <= place["h"] <= COLUMNS
            )
            if not fits:
                return False
            new = old | place
            new.pop("hidden", None)
            if row.get("hidden") is True:
                new["hidden"] = True
            if row.get("removed") is not True:
                ready.append(new)
    except (AttributeError, KeyError, OverflowError, RecursionError, TypeError, ValueError):
        return False
    if rows:
        return False
    dashboard.widgets = ready
    return True
