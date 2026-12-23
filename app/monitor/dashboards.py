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


KINDS = {
    kind.key: kind
    for kind in (
        Kind(GATEWAY, "Băng thông Internet", "Lưu lượng của thiết bị cửa ngõ", w=7),
        Kind("places", "Theo địa điểm", "Bao nhiêu thiết bị đang kết nối", w=5),
        Kind("disks", "Ổ đĩa gần đầy", "5 ổ đĩa, datastore, volume dùng nhiều nhất"),
        Kind("cpu", "CPU cao nhất", "5 thiết bị có CPU cao nhất"),
        Kind("ram", "RAM cao nhất", "5 thiết bị có RAM cao nhất"),
        Kind("hardware", "Phần cứng cần xử lý", "Ổ cứng, RAID, nguồn, quạt đang báo lỗi"),
        Kind("expiry", "Sắp hết hạn", "Bảo hành, SSL, tên miền, bản quyền trong 60 ngày"),
        Kind(DEVICE_CHART, "Biểu đồ của một thiết bị", "CPU, RAM, băng thông, ổ đĩa", w=6),
    )
}
# Trang có sẵn khi mở lần đầu.
FIRST_NAME = "Tổng quan"
FIRST = (
    (GATEWAY, 0, 0, 7, 4),
    ("places", 7, 0, 5, 4),
    ("disks", 0, 4, 4, 4),
    ("cpu", 4, 4, 4, 4),
    ("expiry", 8, 4, 4, 4),
)


def of_user(user):
    """Các trang của tài khoản. Mở lần đầu thì tạo sẵn một trang."""
    found = list(Dashboard.objects.filter(owner=user))
    if found:
        return found
    widgets = [
        {"id": number, "kind": kind, "x": x, "y": y, "w": w, "h": h}
        for number, (kind, x, y, w, h) in enumerate(FIRST, 1)
    ]
    first, _ = Dashboard.objects.get_or_create(
        owner=user, name=FIRST_NAME, defaults={"widgets": widgets}
    )
    return [first]


def shown(dashboard):
    """Các ô đang hiện, xếp theo thứ tự đọc. Điện thoại xếp một cột theo đúng thứ tự này."""
    rows = [item for item in dashboard.widgets if not item.get("hidden")]
    return sorted(rows, key=lambda item: (item["y"], item["x"]))


def hidden(dashboard):
    return [item for item in dashboard.widgets if item.get("hidden")]


def find(dashboard, number):
    return next((item for item in dashboard.widgets if item["id"] == number), None)


def decorate(widgets):
    """Thêm tiêu đề, thiết bị, biểu đồ để đưa ra trang."""
    devices = Device.objects.select_related("site").in_bulk(
        {item["device"] for item in widgets if item.get("device")}
    )
    gateway = None
    if any(item["kind"] == GATEWAY for item in widgets):
        row = (
            Monitor.objects.running()
            .filter(is_gateway=True)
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
        if kind.key == GATEWAY:
            device, chart = gateway, charts.CHARTS["port"]
            title = f"{kind.title}, {device.site.name}" if device else kind.title
        elif kind.key == DEVICE_CHART:
            chart = charts.CHARTS[item["chart"]]
            title = f"{chart.title}, {device.name}" if device else chart.title
            if chart.by and item.get("item"):
                title += f", {charts.readable(item['item'])}"
        ready.append(item | {"title": title, "device": device, "chart": chart, "about": kind})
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
