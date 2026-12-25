from datetime import datetime, timedelta
from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from assistant.models import AiSettings
from core.params import choice_param, id_param, text_param
from inventory.models import Device
from ipam.models import IpAddress
from masking.secrets import redact

from . import chart, store

ROWS = 200
# Số dòng gửi cho AI giải thích, nhiều hơn thì tốn mà không rõ hơn.
FOR_AI = 40
PERIODS = {
    "15p": ("15 phút qua", timedelta(minutes=15)),
    "1h": ("1 giờ qua", timedelta(hours=1)),
    "6h": ("6 giờ qua", timedelta(hours=6)),
    "24h": ("24 giờ qua", timedelta(hours=24)),
    "7d": ("7 ngày qua", timedelta(days=7)),
    "30d": ("30 ngày qua", timedelta(days=30)),
    "chon": ("Tự chọn", None),
}
NAMES = ("Khẩn cấp", "Báo động", "Nghiêm trọng", "Lỗi", "Cảnh báo", "Lưu ý", "Thông tin", "Gỡ lỗi")
CHIPS = ("chip-danger",) * 4 + ("chip-warning",)
# Loại thiết bị nên gửi nhật ký. Thiếu thì trang Nguồn gửi nhắc.
EXPECTED = (
    Device.Kind.FIREWALL,
    Device.Kind.ROUTER,
    Device.Kind.SWITCH,
    Device.Kind.WIFI,
    Device.Kind.SERVER,
    Device.Kind.STORAGE,
)


def around(device_id, moment, minutes=10):
    """Địa chỉ trang nhật ký của thiết bị, trước sau một thời điểm."""
    at, wide = timezone.localtime(moment), timedelta(minutes=minutes)
    data = {
        "thiet-bi": device_id,
        "khoang": "chon",
        "tu": f"{at - wide:%Y-%m-%dT%H:%M}",
        "den": f"{at + wide:%Y-%m-%dT%H:%M}",
    }
    return f"{reverse('nhat-ky')}?{urlencode(data)}"


def owners():
    """Địa chỉ nào của thiết bị nào. IP quản trị được ưu tiên hơn IP khác."""
    others = IpAddress.objects.filter(device__is_active=True).select_related("device")
    found = {row.address: row.device for row in others}
    devices = Device.objects.filter(is_active=True).exclude(mgmt_ip=None)
    return found | {device.mgmt_ip: device for device in devices}


def _moment(request, name):
    """Ô ngày giờ của trình duyệt không kèm múi giờ, hiểu là giờ của EveSystem."""
    try:
        found = parse_datetime(request.GET.get(name, ""))
    except ValueError:
        return None
    if found is None or found.year < 2000 or found.year > 2100:
        return None
    return timezone.make_aware(found) if timezone.is_naive(found) else found


def _period(request, now):
    """(tên khoảng, từ lúc, tới lúc)."""
    key = choice_param(request, "khoang", PERIODS) or "1h"
    if key != "chon":
        return key, now - PERIODS[key][1], now
    end = _moment(request, "den") or now
    start = _moment(request, "tu") or end - timedelta(hours=1)
    return key, *sorted((start, end))


@never_cache
@require_safe
def log_list(request):
    now, whose = timezone.now(), owners()
    key, start, end = _period(request, now)
    device_id, address = id_param(request, "thiet-bi"), text_param(request, "ip", 45)
    addresses = None
    if device_id:
        addresses = tuple(ip for ip, device in whose.items() if device.pk == device_id)
    elif address:
        addresses = (address,)
    before = request.GET.get("truoc", "")
    is_next = bool(store.STAMP.fullmatch(before))
    look = store.Look(
        start=store.stamp(start),
        end=before if is_next else store.stamp(end),
        text=text_param(request, "tim"),
        level=choice_param(request, "muc", store.LEVELS),
        addresses=addresses,
    )
    rows, total, problem, drawn = [], None, "", None
    try:
        if addresses != ():
            rows = store.lines(look, ROWS)
            if rows and not is_next:
                drawn = chart.draw(look, start, end, request.GET)
            if len(rows) < ROWS:
                total = len(rows)
            else:
                total = drawn["total"] if drawn else store.count(look)
    except store.StoreDown:
        problem = "Kho nhật ký chưa trả lời. Trên VM chạy docker compose ps nhat-ky để xem."
    except store.TooWide:
        problem = "Tìm quá lâu nên đã dừng. Chọn khoảng thời gian ngắn hơn hoặc một thiết bị."
    shown = [_shown(row, whose.get(row.address)) for row in rows]
    older = request.GET.copy()
    older["truoc"] = rows[-1].stamp if len(rows) == ROWS else ""
    context = {
        "rows": shown,
        "total": total,
        "chart": drawn,
        "problem": problem,
        "older": older.urlencode() if older["truoc"] else "",
        "is_next": is_next,
        "periods": [(name, label) for name, (label, _) in PERIODS.items()],
        "period": key,
        "start": timezone.localtime(start),
        "end": timezone.localtime(end),
        "levels": [(name, row[0]) for name, row in store.LEVELS.items()],
        "level": look.level,
        "text": look.text,
        "address": address if not device_id else "",
        "devices": sorted({d.pk: d for d in whose.values()}.values(), key=lambda d: d.name),
        "device_id": device_id,
        "for_ai": _for_ai(shown) if AiSettings.load().is_on else "",
    }
    return render(request, "logs/list.html", context)


def _shown(row, device):
    known = row.severity is not None
    return {
        "at": row.at,
        "device": device,
        "address": row.address,
        "app": row.app,
        "text": redact(row.text),
        "level": NAMES[row.severity] if known else "",
        "chip": CHIPS[row.severity] if known and row.severity < len(CHIPS) else "",
    }


def _for_ai(shown):
    """Dòng cũ trước dòng mới. Trang hỏi AI vẫn che, vẫn cho xem lại trước khi gửi."""
    found = [
        f"{timezone.localtime(row['at']):%d/%m %H:%M:%S} "
        f"{row['device'] or row['address']} {row['app']} {row['text']}"
        for row in shown[:FOR_AI]
    ]
    return "\n".join(reversed(found))[:28_000]


@never_cache
@require_safe
def source_list(request):
    """Ai đang gửi, địa chỉ nào chưa biết của ai, thiết bị nào chưa gửi."""
    now, whose = timezone.now(), owners()
    problem, found = "", {}
    try:
        found = store.sources(store.stamp(now - timedelta(days=1)), store.stamp(now))
    except (store.StoreDown, store.TooWide):
        problem = "Kho nhật ký chưa trả lời. Trên VM chạy docker compose ps nhat-ky để xem."
    never = datetime.min.replace(tzinfo=now.tzinfo)
    rows = [
        {"address": ip, "device": whose.get(ip), "count": count, "last": last}
        for ip, (count, last) in found.items()
    ]
    rows.sort(key=lambda row: (row["device"] is not None, -(row["last"] or never).timestamp()))
    sending = {row["device"].pk for row in rows if row["device"]}
    silent = Device.objects.filter(is_active=True, kind__in=EXPECTED).exclude(pk__in=sending)
    context = {
        "rows": rows,
        "problem": problem,
        "silent": [] if problem else silent.select_related("site").order_by("name"),
    }
    return render(request, "logs/sources.html", context)
