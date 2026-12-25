"""Tìm nhanh bằng Ctrl + K: thiết bị, IP, sự cố, việc, mở trang, mở thao tác.

Chỉ đưa ra địa chỉ để mở. Quyền vẫn do từng trang kiểm, dòng người dùng không mở được thì bỏ.
"""

from urllib.parse import urlencode

from django.db.models import Case, When
from django.urls import reverse

from accounts.roles import can_open
from alerts.models import Incident
from core.find import bare, words
from core.menu import GROUPS
from inventory.models import Device
from ipam.models import IpAddress

from .models import Task

SHOWN = 5
# (tên địa chỉ, hình, chữ, từ khác hay gõ). Các dòng đầu hiện sẵn khi chưa gõ gì.
ACTIONS = [
    ("ghi-nhanh", "plus", "Ghi nhanh việc", "them viec moi tao"),
    ("thay-doi-them", "change", "Lập phiếu thay đổi", "them tao"),
    ("ke-hoach-them", "plan", "Lập kế hoạch", "them tao lich"),
    ("thiet-bi-them", "server", "Thêm thiết bị", "khai bao tao moi"),
    ("nhap-excel", "upload", "Nhập thiết bị từ Excel", "import them"),
    ("quy-trinh-them", "sop", "Thêm quy trình", "sop tao"),
    ("het-han-them", "expiry", "Thêm ngày hết hạn", "license bao hanh ssl"),
    ("duong-noi-them", "topology", "Thêm đường nối", "day cap noi so do"),
    ("tem-in", "qr", "In tem QR", "nhan dan"),
]
PAGES = [
    ("dia-diem", "site", "Địa điểm", "chi nhanh van phong"),
    ("so-do-dia-diem", "topology", "Sơ đồ các địa điểm", "vpn internet"),
    ("so-do-may-chu", "vm", "Sơ đồ máy chủ", "may ao"),
    ("so-do-vung", "zone", "Sơ đồ vùng mạng", "vlan policy"),
    ("cai-dat", "settings", "Cài đặt", "tai khoan mat khau mfa doi ten anh"),
    ("giao-dien", "palette", "Hiển thị", "doi giao dien mau sang toi theme co chu"),
    ("robot-cai-dat", "chat", "Trợ lý Eve", "robot nut nhanh lien he"),
    ("sao-luu", "backupsrv", "Sao lưu EveSystem", "backup khoi phuc"),
    ("kiem-toan", "history", "Nhật ký kiểm toán", "audit ai lam gi"),
    ("gioi-thieu", "info", "Giới thiệu", "phien ban ban quyen ma nguon mo"),
    ("nguong", "filter", "Ngưỡng cảnh báo", "cpu ram"),
    ("mau-bao-cao", "report", "Mẫu báo cáo", "file mau cong ty word excel"),
    ("bao-tri", "maintenance", "Lịch bảo trì", "tat canh bao tam dung"),
    ("kenh-gui", "send", "Kênh gửi cảnh báo", "zalo telegram email"),
]
# Gõ "ssh fw-truso", "cổng sw-core" thì mở thẳng thao tác đó trên thiết bị.
VERBS = [
    ("ket noi", "connect"),
    ("ssh", "connect"),
    ("rdp", "connect"),
    ("cong", "ports"),
    ("so do", "map"),
    ("ghi viec", "note"),
    ("viec", "note"),
    ("cau hinh", "config"),
]
# Thiết bị phải có gì thì làm được thao tác đó.
NEEDS = {"connect": {"mgmt_ip__isnull": False}, "ports": {"kind": Device.Kind.SWITCH}}


def _item(icon, title, note, url, level=""):
    return {"icon": icon, "title": title, "note": note, "url": url, "level": level}


def doings(device, user):
    """Thao tác mở được với một thiết bị: {mã: dòng}."""
    found = {}
    if device.is_active and device.mgmt_ip:
        found["connect"] = _item(
            "session",
            f"Kết nối {device.name}",
            "SSH, RDP, web",
            reverse("ssh-mo", args=[device.pk]),
        )
    if device.kind == Device.Kind.SWITCH:
        found["ports"] = _item(
            "switch",
            f"Cổng của {device.name}",
            "Đang nối, tắt, có lỗi",
            reverse("cong-switch-xem", args=[device.pk]),
        )
    if device.is_active:
        place = urlencode({"dia-diem": device.site_id, "thiet-bi": device.pk})
        found["map"] = _item(
            "topology", f"{device.name} trên sơ đồ", "Sơ đồ mạng", f"{reverse('so-do')}?{place}"
        )
        found["note"] = _item(
            "plus",
            f"Ghi việc cho {device.name}",
            "Ghi nhanh việc",
            f"{reverse('ghi-nhanh')}?thiet-bi={device.pk}",
        )
        found["config"] = _item(
            "backupnet",
            f"Bản cấu hình của {device.name}",
            "Backup thiết bị",
            reverse("backup-tb", args=[device.pk]),
        )
    return {code: row for code, row in found.items() if can_open(user, row["url"])}


def verb(text):
    """(thao tác, phần còn lại). Không mở đầu bằng thao tác nào thì là ("", text)."""
    parts = words(text)
    for phrase, code in VERBS:
        size = len(phrase.split())
        if len(parts) > size and bare(" ".join(parts[:size])) == phrase:
            return code, " ".join(parts[size:])
    return "", text


def _commands(text, user):
    wanted = [bare(word) for word in words(text)]
    rows = [(*row, "") for row in ACTIONS]
    rows += [
        (name, icon, label, bare(title), title)
        for _, title, _, items in GROUPS
        for name, icon, label, _ in items
    ]
    rows += [(*row, "Mở trang") for row in PAGES]
    found = [
        _item(icon, label, note, reverse(name))
        for name, icon, label, more, note in rows
        if all(word in f"{bare(label)} {more}" for word in wanted) and can_open(user, reverse(name))
    ]
    # Tên bắt đầu bằng chữ đang gõ đứng trước, còn lại giữ thứ tự trên menu.
    start = " ".join(wanted)
    return sorted(found, key=lambda row: not bare(row["title"]).startswith(start))


def _devices(text, code):
    """Tên bắt đầu bằng chữ đang gõ đứng trước. Có thao tác thì chỉ lấy thiết bị làm được."""
    first = Case(When(name__istartswith=text, then=0), default=1)
    found = Device.objects.select_related("site").search(text)
    if code:
        found = found.filter(is_active=True, **NEEDS.get(code, {}))
    return list(found.order_by(first, "-is_active", "name")[:SHOWN])


def incident_item(row):
    return _item(
        "incident",
        row.title,
        row.site.name if row.site else "",
        reverse("su-co-cho-loi", args=[row.pk]),
        "danger" if row.is_critical else "warning",
    )


def find(text, user):
    """[(tên nhóm, các dòng)], nhóm trống thì bỏ."""
    incidents = Incident.objects.open().urgent_first().select_related("site", "device")
    if not text:
        groups = [
            ("Thao tác", _commands("", user)[:SHOWN]),
            ("Sự cố đang mở", [incident_item(row) for row in incidents[:3]]),
        ]
        return [group for group in groups if group[1]]
    code, rest = verb(text)
    devices = _devices(rest, code)
    if code:
        rows = [doings(device, user).get(code) for device in devices]
        chosen = [row for row in rows if row]
    else:
        chosen = list(doings(devices[0], user).values()) if len(devices) == 1 else []
    trouble = {row.device_id: row for row in incidents if row.device_id}
    device_rows = []
    for device in devices:
        note = ", ".join(
            filter(None, [device.get_kind_display(), device.site.name, device.mgmt_ip or ""])
        )
        sick = trouble.get(device.pk)
        level = ("danger" if sick.is_critical else "warning") if sick else ""
        device_rows.append(_item(device.icon, device.name, note, device.get_absolute_url(), level))
    addresses = (
        IpAddress.objects.filter(is_mgmt=False)
        .select_related("subnet__site", "device")
        .search(text)
    )
    tasks = Task.objects.with_day().kept().search(text).order_by("-day", "-id")
    commands = _commands(text, user)
    groups = [
        ("Thao tác", chosen),
        ("Thiết bị", device_rows),
        ("Mở trang, thao tác", commands[:SHOWN]),
        (
            "IP đã ghi",
            [
                _item(
                    "ip",
                    str(row.address),
                    f"{row.owner}, {row.subnet.site.name}",
                    f"{reverse('ip')}?dai={row.subnet_id}",
                )
                for row in addresses[:SHOWN]
            ],
        ),
        (
            "Việc",
            [
                _item(row.icon, row.title, f"{row.day:%d/%m/%Y}", row.get_absolute_url())
                for row in tasks[:SHOWN]
            ],
        ),
    ]
    return [group for group in groups if group[1]]
