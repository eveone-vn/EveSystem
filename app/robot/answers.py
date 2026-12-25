"""Câu trả lời của các nút nhanh. Không dùng AI, không cần Internet, số liệu đọc lúc bấm.

Mỗi hàm nhận (người dùng, phần ghi thêm) rồi trả về nội dung cho templates/robot/<mã>.html.
"""

import re
from collections import Counter
from dataclasses import dataclass

from django.urls import reverse
from django.utils import timezone

from accounts.roles import can_open
from alerts import advice
from alerts.models import Incident
from connect.models import Session
from core.find import bare
from expiry.items import due_soon
from internet import quality
from internet.models import latest
from inventory.models import Device
from monitor.charts import busiest_port, scale_of
from monitor.desk import Desk
from monitor.prometheus import query
from monitor.templatetags.so_lieu import so
from reports.figures import Report
from work.finder import NEEDS, doings, incident_item
from work.models import Task

from .models import Contact

SHOWN = 5
PERIODS = {"ngay": "Hôm nay", "tuan": "Tuần này", "thang": "Tháng này"}


def alerts(user, more=""):
    rows = list(Incident.objects.open().urgent_first().select_related("site", "device"))
    return {
        "rows": [incident_item(row) for row in rows[:SHOWN]],
        "total": len(rows),
        "more": len(rows) - SHOWN,
        "critical": sum(row.is_critical for row in rows),
        "waiting": sum(row.needs_ack for row in rows),
        "first": advice.steps(rows[0])[0] if rows else "",
    }


def report(user, more=""):
    period = more if more in PERIODS else "ngay"
    today = timezone.localdate()
    found = Report(month=today, today=today, period=period)
    runs = sum(row["total"] for row in found.backups)
    good = sum(row["good"] for row in found.backups)
    notes = [row.title for row in found.incidents if row.is_open][:2]
    if found.overdue:
        notes.append(f"{found.overdue} việc quá hạn")
    return {
        "title": PERIODS[period],
        "now": timezone.localtime(),
        "numbers": [
            (len(found.incidents), "sự cố"),
            (sum(not row.is_open for row in found.incidents), "sự cố đã hết"),
            (f"{good}/{runs}" if runs else "Chưa có", "lần backup đạt"),
            (f"{found.closed}/{found.total}", "việc đã xong"),
        ],
        "outage": found.outage,
        "notes": notes,
        "others": [(key, name) for key, name in PERIODS.items() if key != period],
        "month_url": reverse("bao-cao") if period == "thang" else "",
    }


def backup(user, more=""):
    jobs = Desk(user).jobs
    bad = [row for row in jobs if row.late or not row.is_ok]
    return {"total": len(jobs), "good": len(jobs) - len(bad), "rows": bad[:SHOWN], "bad": len(bad)}


def outside():
    """Ping ra Internet, lượt speed test gần nhất."""
    numbers, target, test = [], quality.best(quality.targets()), latest()
    if target:
        if target.ms is not None:
            numbers.append((f"{target.ms:.0f} ms", "Internet trả lời"))
        numbers.append((f"{so(target.loss)}%", "mất gói"))
    if test:
        at = f"{timezone.localtime(test.created_at):%H:%M %d/%m}"
        numbers.append((f"{test.down:.0f}/{test.up:.0f} Mbps", f"speed test {at}"))
    return {"net": numbers, "said": quality.said(target) if target else ""}


def internet(user, more=""):
    desk = Desk(user)
    gateways = desk.gateways[:SHOWN]
    if not gateways:
        return {"rows": []} | outside()
    delays = {row.device_id: row.value for row in query("eve:latency:ms")}
    ways = {}
    for way in ("in", "out"):
        rows = query(f"eve:port:{way}_bps")
        ways[way] = {(row.device_id, row.labels.get("port")): row.value for row in rows}
    vpns = Counter()
    for row in query("eve:vpn:up"):
        vpns[row.device_id, bool(row.value)] += 1
    found = []
    for device in gateways:
        port = busiest_port(device.pk)
        now = [ways[way].get((device.pk, port), 0) for way in ("in", "out")]
        divide, unit = scale_of(max(now))
        up, down = vpns[device.pk, True], vpns[device.pk, False]
        numbers = [
            (f"{now[0] / divide:.0f} {unit}", "đang tải vào"),
            (f"{now[1] / divide:.0f} {unit}", "đang gửi ra"),
        ]
        if device.pk in delays:
            numbers.append((f"{delays[device.pk]:.0f} ms", "thời gian trả lời"))
        if up or down:
            numbers.append((f"{up}/{up + down}", "VPN đang nối"))
        is_up = desk.online.get(device.pk)
        found.append({"device": device, "is_up": is_up, "numbers": numbers})
    return {"rows": found} | outside()


def add_task(user, more=""):
    return {}


def connect(user, more=""):
    """Chưa gõ tên thì đưa thiết bị vừa mở gần đây."""
    able = Device.objects.select_related("site").filter(is_active=True, **NEEDS["connect"])
    if more:
        devices = list(able.search(more).order_by("name")[:SHOWN])
    else:
        used = Session.objects.filter(user=user, device__in=able).order_by("-asked_at")
        order = list(dict.fromkeys(used.values_list("device", flat=True)[:50]))[:SHOWN]
        by_id = able.in_bulk(order)
        devices = [by_id[pk] for pk in order]
    rows = []
    for device in devices:
        if row := doings(device, user).get("connect"):
            rows.append(row | {"title": device.name, "note": f"{device.mgmt_ip}, {device.site}"})
    return {"rows": rows, "text": more, "devices_url": reverse("thiet-bi")}


def expiry(user, more=""):
    found = due_soon()
    coming = [row for row in found if row.left >= 0]
    past = len(found) - len(coming)
    return {"rows": coming[:SHOWN], "more": max(0, len(coming) - SHOWN), "past": past}


def contact(user, more=""):
    return {"contact": Contact.load()}


@dataclass(frozen=True)
class Button:
    key: str
    icon: str
    title: str
    # Trang chứa cùng số liệu. Không mở được trang đó thì cũng không có nút này.
    page: str
    build: object
    # Các cách gõ. Khớp trọn câu thì trả lời ngay, không gửi cho AI.
    phrases: tuple

    def can_use(self, user):
        return not self.page or can_open(user, reverse(self.page))


BUTTONS = {
    row.key: row
    for row in (
        Button("canh-bao", "incident", "Cảnh báo", "su-co", alerts, ("canh bao", "su co")),
        Button(
            "bao-cao",
            "report",
            "Báo cáo hôm nay",
            "bao-cao",
            report,
            ("bao cao", "tom tat", "tong ket"),
        ),
        Button("backup", "backupsrv", "Backup", "backup", backup, ("backup", "sao luu")),
        Button(
            "internet",
            "internet",
            "Internet",
            "so-do-dia-diem",
            internet,
            ("internet", "bang thong", "vpn"),
        ),
        Button(
            "them-viec",
            "plus",
            "Thêm việc",
            "ghi-nhanh",
            add_task,
            ("them viec", "ghi viec", "tao viec"),
        ),
        Button(
            "ket-noi",
            "session",
            "Kết nối nhanh",
            "ket-noi",
            connect,
            ("ket noi nhanh", "ket noi", "ssh", "rdp"),
        ),
        Button(
            "het-han",
            "expiry",
            "Sắp hết hạn",
            "het-han",
            expiry,
            ("sap het han", "het han", "bao hanh", "ssl"),
        ),
        Button(
            "lien-he",
            "send",
            "Liên hệ",
            "",
            contact,
            ("lien he", "ho tro", "zalo", "fanpage"),
        ),
    )
}

# Chữ đệm hay đứng đầu, cuối câu.
BEFORE = r"(?:(?:cho (?:anh|em|toi|minh) )?(?:xem|mo|hien) )?(?:cac |danh sach )?"
AFTER = r"(?: (?:dang mo|hien tai|hom nay|nhanh|di|nhe))*"
DAYS = {"hom nay": "ngay", "ngay": "ngay", "tuan nay": "tuan", "tuan": "tuan"}
DAYS |= {"thang nay": "thang", "thang": "thang"}
NEW_TASK = re.compile(r"^\s*(?:thêm|them|ghi|tạo|tao)\s+(?:nhanh\s+)?(?:việc|viec)\s*:?\s*", re.I)
OPEN_DEVICE = re.compile(r"^\s*(?:ssh|rdp|kết nối|ket noi)\s+(?:tới |toi |vào |vao )?(.+)$", re.I)


def understand(text, user, is_loose=False):
    """(mã nút, phần ghi thêm) khi câu là một việc quen thuộc, không phải thì ("", "").

    is_loose: không có AI để hỏi nên chỉ cần câu có nhắc tới là được.
    """
    if found := NEW_TASK.match(text):
        return "them-viec", text[found.end() :].strip()
    said = " ".join(re.sub(r"[?!.,:]", " ", bare(text)).split())
    for button in BUTTONS.values():
        for phrase in button.phrases:
            if re.fullmatch(f"{BEFORE}{phrase}{AFTER}", said):
                return button.key, ""
    if found := re.fullmatch(rf"{BEFORE}(?:bao cao|tom tat|tong ket) ({'|'.join(DAYS)})", said):
        return "bao-cao", DAYS[found[1]]
    if (found := OPEN_DEVICE.match(text)) and connect(user, found[1].strip())["rows"]:
        return "ket-noi", found[1].strip()
    if is_loose:
        for button in BUTTONS.values():
            if any(re.search(rf"\b{phrase}\b", said) for phrase in button.phrases):
                return button.key, ""
    return "", ""


# Thêm việc

KINDS = [
    (Task.Kind.REPAIR, r"\b(sua|thay|khac phuc)\b"),
    (Task.Kind.MAINTENANCE, r"\b(bao tri|cap nhat|nang cap|gia han|ve sinh|backup)\b"),
    (Task.Kind.SUPPORT, r"\b(ho tro|cai|cap|tao|huong dan)\b"),
]


def kind_of(title):
    """Đoán loại việc theo chữ, sai thì người dùng sửa ở trang của việc."""
    said = bare(title)
    return next((kind for kind, words in KINDS if re.search(words, said)), Task.Kind.CHECK)
