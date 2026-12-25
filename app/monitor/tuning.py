"""AI đề xuất chu kỳ đọc: viết tình trạng đọc số liệu thành chữ, đọc đề xuất, nhận, hoàn tác.

AI chỉ chọn trong các mức có sẵn của pace.py. Mức không có, thời gian ngoài giới hạn, thiết bị không
nằm trong câu hỏi thì bỏ. Nhận đề xuất chỉ đổi cách EveSystem đọc, không đổi gì trên thiết bị.
"""

import re
from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from alerts.models import DeviceThreshold, Incident
from alerts.thresholds import MAIN_KINDS, Thresholds, set_lost
from diagram.advice import NEW, TAKEN, Stale

from . import pace
from .models import Monitor
from .prometheus import query

KIND = "chu_ky"
DAYS = 7
MOST = 30
# Dưới các mức này là đọc chập chờn, % số lần trả lời.
PING_FINE, DATA_FINE = 99.5, 98
LOST_FINE = 2
LEAST_LOST = 60
# Tường lửa, máy chủ im 10 phút mới báo thì đã quá muộn.
MOST_LOST_MAIN, MOST_LOST = 600, 1800
KEY = re.compile(r"tb-(\d{1,9})", re.ASCII)
PACES = {
    "nhanh": Monitor.Pace.FAST,
    "thuong": Monitor.Pace.NORMAL,
    "kien-nhan": Monitor.Pace.PATIENT,
}
WORDS = {value: name for name, value in PACES.items()}
PINGS = (int(Monitor.PingEvery.FAST), int(Monitor.PingEvery.NORMAL))
WHY = "AI đề xuất theo tình trạng đọc số liệu"


def _numbers(expression, scale=1):
    return {row.device_id: row.value * scale for row in query(expression)}


class Health:
    """Mỗi thiết bị trả lời đều tới đâu trong 7 ngày qua."""

    def __init__(self, monitors):
        window = f"[{DAYS}d]"
        jobs = '{job=~"snmp|agent"}'
        self.ping = _numbers(
            f'max by (device) (avg_over_time(probe_success{{job="ket-noi"}}{window}))', 100
        )
        self.data = _numbers(f"max by (device) (avg_over_time(up{jobs}{window}))", 100)
        self.slowest = _numbers(
            f"max by (device) (max_over_time(scrape_duration_seconds{jobs}{window}))"
        )
        since = timezone.now() - timedelta(days=DAYS)
        rows = Incident.objects.filter(
            device__in=[row.device_id for row in monitors],
            kind=Incident.Kind.LOST,
            started_at__gt=since,
        )
        self.lost = Counter(rows.values_list("device_id", flat=True))

    def is_shaky(self, key):
        return (
            self.ping.get(key, 100) < PING_FINE
            or self.data.get(key, 100) < DATA_FINE
            or self.lost[key] >= LOST_FINE
        )

    def rank(self, key):
        return min(self.ping.get(key, 100), self.data.get(key, 100)), -self.lost[key]


def monitors_of(device_id=None):
    rows = Monitor.objects.running().select_related("device").order_by("device__name")
    return list(rows.filter(device_id=device_id) if device_id else rows)


def shaky(monitors):
    """(tình trạng, các thiết bị đọc chập chờn, chập chờn nhất đứng trước)."""
    health = Health(monitors)
    found = [row for row in monitors if health.is_shaky(row.device_id)]
    return health, sorted(found, key=lambda row: health.rank(row.device_id))[:MOST]


def _now(monitor, every, limits):
    seconds, _ = limits.lost(monitor)
    return {
        "ping": every[monitor.device_id],
        "pace": str(monitor.pace),
        "lost": seconds,
    }


def _percent(value):
    return "chưa có số liệu" if value is None else f"{value:.1f}% số lần"


def describe(monitors, health):
    """Không có IP. Tên thiết bị được che ở bước sau."""
    every, limits = pace.ping_seconds(monitors), Thresholds()
    rows = []
    for monitor in monitors:
        device, key = monitor.device, monitor.device_id
        now = _now(monitor, every, limits)
        most = MOST_LOST_MAIN if _is_main(monitor) else MOST_LOST
        facts = [
            device.name,
            device.get_kind_display(),
            f"{device.vendor} {device.model}".strip(),
            f"đọc bằng {monitor.get_method_display()}",
            f"{DAYS} ngày qua trả lời ping {_percent(health.ping.get(key))}",
        ]
        if monitor.method != Monitor.Method.PING:
            facts.append(f"đọc được số liệu {_percent(health.data.get(key))}")
        if key in health.slowest:
            facts.append(f"lần đọc lâu nhất {health.slowest[key]:.0f} giây")
        facts.append(f"{health.lost[key]} lần báo mất kết nối")
        lost = f"{now['lost']} giây" if now["lost"] else "đang tắt, không đề xuất"
        facts.append(
            f"đang đặt: ping {now['ping']} giây, nhịp {WORDS[now['pace']]}, bao_mat {lost}"
            f" (được chọn {LEAST_LOST} tới {most})"
        )
        rows.append(f"tb-{key}: {', '.join(fact for fact in facts if fact)}")
    return "\n".join(rows)


def _is_main(monitor):
    return monitor.device.kind in MAIN_KINDS or monitor.is_gateway


# Đọc đề xuất


def _whole(value, allowed):
    return value if type(value) is int and value in allowed else None


def _wanted(monitor, raw, now):
    """Các mức khác hiện tại. Mức sai thì coi như không đề xuất mức đó."""
    most = MOST_LOST_MAIN if _is_main(monitor) else MOST_LOST
    name = raw.get("nhip")
    wanted = {
        "ping": _whole(raw.get("ping"), PINGS),
        "pace": str(PACES[name]) if isinstance(name, str) and name in PACES else None,
        "lost": _whole(raw.get("bao_mat"), range(LEAST_LOST, most + 1)) if now["lost"] else None,
    }
    if monitor.method == Monitor.Method.PING:
        wanted["pace"] = None
    return {key: value for key, value in wanted.items() if value not in (None, now[key])}


def _said(now, wanted):
    """Từng thay đổi thành một dòng: cũ, mới."""
    names = []
    if "ping" in wanted:
        names.append(f"Kiểm tra kết nối: {now['ping']} giây, đổi thành {wanted['ping']} giây")
    if "pace" in wanted:
        old, new = (Monitor.Pace(value).label for value in (now["pace"], wanted["pace"]))
        names.append(f"Đọc số liệu: {old}, đổi thành {new}")
    if "lost" in wanted:
        names.append(f"Báo mất kết nối: sau {now['lost']} giây, đổi thành {wanted['lost']} giây")
    return names


def read(asked, raws, why_of):
    """(đề xuất dùng được, số đề xuất bỏ đi). asked: mã các thiết bị có trong câu hỏi."""
    monitors = {row.device_id: row for row in monitors_of() if row.device_id in asked}
    every, limits = pace.ping_seconds(monitors.values()), Thresholds()
    found = {}
    for raw in raws[:MOST]:
        name = raw.get("thiet_bi") if isinstance(raw, dict) else None
        key = KEY.fullmatch(name) if isinstance(name, str) else None
        monitor = monitors.get(int(key[1])) if key else None
        if monitor is None or monitor.device_id in found:
            continue
        now = _now(monitor, every, limits)
        wanted = _wanted(monitor, raw, now)
        why = why_of(raw) if wanted else ""
        if why:
            found[monitor.device_id] = {
                "kind": KIND,
                "state": NEW,
                "device": monitor.device_id,
                "title": monitor.device.name,
                "names": _said(now, wanted),
                "wanted": wanted,
                "now": {name: now[name] for name in wanted},
                "why": why,
            }
    return list(found.values()), len(raws) - len(found)


def asked_in(data):
    """Mã thiết bị đã đưa cho AI, đọc lại từ chính nội dung câu hỏi."""
    return {int(key) for key in re.findall(r"^tb-(\d{1,9}):", data, re.MULTILINE | re.ASCII)}


# Nhận, hoàn tác


def _open(item):
    rows = Monitor.objects.select_for_update(of=("self",)).select_related("device")
    monitor = rows.filter(device_id=item["device"]).first()
    if monitor is None:
        raise Stale("Thiết bị này không còn khai báo giám sát")
    return monitor


def _check(monitor, expected):
    now = _now(monitor, pace.ping_seconds([monitor]), Thresholds())
    if any(now[name] != value for name, value in expected.items()):
        raise Stale(f"Chu kỳ đọc của {monitor.device} đã được sửa sau lúc hỏi AI")


@transaction.atomic
def take(origin, item):
    """Áp dụng một đề xuất. Ghi lại cách quay về ngay trong đề xuất đó."""
    monitor, wanted = _open(item), item["wanted"]
    _check(monitor, item["now"])
    own = DeviceThreshold.objects.filter(
        device=monitor.device, metric=DeviceThreshold.Metric.LOST
    ).first()
    item["undo"] = {
        "ping_every": monitor.ping_every,
        "pace": str(monitor.pace),
        "lost": [own.seconds, own.reason] if own else None,
    }
    monitor.ping_every = wanted.get("ping", monitor.ping_every)
    monitor.pace = wanted.get("pace", monitor.pace)
    monitor.save()
    if "lost" in wanted:
        set_lost(monitor.device, wanted["lost"], WHY)
    item["state"] = TAKEN


@transaction.atomic
def undo(origin, item):
    monitor, back = _open(item), item["undo"]
    _check(monitor, item["wanted"])
    monitor.ping_every, monitor.pace = back["ping_every"], back["pace"]
    monitor.save()
    if "lost" in item["wanted"]:
        set_lost(monitor.device, *(back["lost"] or (None, "")))
    item["state"], item["undo"] = NEW, None
