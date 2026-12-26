import tempfile
import time
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from core.forms import nfc
from core.params import choice_param, id_param, query_without_page
from core.stats import stat
from core.xlsx import add_table, workbook
from inventory.models import Device, Site
from logs import store
from logs import views as logs
from monitor import charts, status
from monitor.models import Monitor
from monitor.pages import data_page
from monitor.prometheus import PrometheusDown, query_range
from monitor.templatetags.so_lieu import khoang

from . import advice, culprits, notify
from .fixes import carry, fixes
from .forms import MaintenanceForm, SettingsForm, ThresholdForm
from .models import (
    AlertSettings,
    DeviceThreshold,
    Incident,
    IncidentEvent,
    Kind,
    Level,
    Maintenance,
    NormalFlow,
    PopUp,
)
from .quiet import unclaimed
from .spots import spot

PER_PAGE = 50
DAYS = {"7": "7 ngày qua", "30": "30 ngày qua", "90": "90 ngày qua", "tat-ca": "Từ trước tới nay"}
HALF_HOUR = 1800
HOUR = timedelta(hours=1)
Event = IncidentEvent.Kind


def _filtered(request):
    chosen = {
        "dia_diem": id_param(request, "dia-diem"),
        "muc": choice_param(request, "muc", Level.values),
        "ngay": choice_param(request, "ngay", DAYS) or "7",
    }
    rows = Incident.objects.select_related("site", "device", "acked_by")
    if chosen["dia_diem"] is not None:
        rows = rows.filter(site=chosen["dia_diem"])
    if chosen["muc"]:
        rows = rows.filter(level=chosen["muc"])
    ended = rows.filter(ended_at__isnull=False)
    if chosen["ngay"] != "tat-ca":
        ended = ended.filter(ended_at__gte=timezone.now() - timedelta(days=int(chosen["ngay"])))
    return rows.open().order_by("level", "-started_at"), ended, chosen


HISTORY = 30
BAR_HEIGHT = 96


def _stats(open_rows, recent):
    """Bốn ô đầu trang Sự cố."""
    critical = sum(row.is_critical for row in open_rows)
    alone = sum(row.needs_ack for row in open_rows)
    acked = [(row.acked_at - row.started_at).total_seconds() for row in recent if row.acked_at]
    mean = khoang(sum(acked) / len(acked)) if acked else "Chưa có"
    number, unit = mean.split()[:2] if acked else (mean, "")
    return [
        stat("incident", "Khẩn cấp", critical, "đang mở", "danger" if critical else "ok"),
        stat(
            "warn",
            "Cảnh báo",
            len(open_rows) - critical,
            "đang mở",
            "warning" if len(open_rows) > critical else "ok",
        ),
        stat("eye", "Chưa ai nhận", alone, "cần bấm Nhận", "warning" if alone else "ok"),
        stat("clock", "Nhận xử lý sau", number, f"trung bình {HISTORY} ngày qua", "", unit=unit),
    ]


def _bars(recent, today):
    """Số sự cố bắt đầu mỗi ngày, mức Khẩn cấp nằm dưới."""
    days = [today - timedelta(days=back) for back in range(HISTORY - 1, -1, -1)]
    counts = {day: [0, 0] for day in days}
    for row in recent:
        day = timezone.localdate(row.started_at)
        if day in counts:
            counts[day][not row.is_critical] += 1
    top = max((sum(pair) for pair in counts.values()), default=0)
    bars = []
    for index, (day, (critical, warning)) in enumerate(counts.items()):
        low, high = (round(BAR_HEIGHT * n / top) if top else 0 for n in (critical, warning))
        bars.append(
            {
                "day": day,
                "critical": critical,
                "warning": warning,
                "x": index * 15 + 30,
                "low": low,
                "low_y": BAR_HEIGHT + 8 - low,
                "high": max(high - 2, 1) if high else 0,
                "high_y": BAR_HEIGHT + 8 - low - high,
                "is_marked": (HISTORY - 1 - index) % 7 == 0,
            }
        )
    return {"bars": bars, "top": top, "total": sum(sum(pair) for pair in counts.values())}


@never_cache
@require_safe
def incident_list(request):
    still, ended, chosen = _filtered(request)
    still = list(still.select_related("device"))
    recent = Incident.objects.filter(started_at__gte=timezone.now() - timedelta(days=HISTORY))
    if chosen["dia_diem"] is not None:
        recent = recent.filter(site=chosen["dia_diem"])
    recent = list(recent.only("started_at", "acked_at", "level"))
    context = {
        "open": still,
        "stats": _stats(still, recent),
        "chart": _bars(recent, timezone.localdate()),
        "page": Paginator(ended, PER_PAGE).get_page(request.GET.get("trang")),
        "chosen": chosen,
        "sites": Site.objects.all(),
        "levels": Level.choices,
        "days": DAYS.items(),
        "days_label": DAYS[chosen["ngay"]],
        "query": query_without_page(request),
        "filtering": chosen["dia_diem"] is not None or chosen["muc"],
        "now": timezone.now(),
    }
    return render(request, "alerts/incident_list.html", context)


@never_cache
@require_safe
def incident_export(request):
    still, ended, chosen = _filtered(request)
    rows = [*still, *ended]
    record(
        AuditEvent.Action.EXPORT, f"Sự cố, Excel, {DAYS[chosen['ngay']].lower()}, {len(rows)} dòng"
    )
    columns = [
        ("Sự cố", 50),
        ("Địa điểm", 20),
        ("Mức", 12),
        ("Bắt đầu", 20),
        ("Hết lúc", 20),
        ("Kéo dài (phút)", 14),
        ("Nhận lúc", 20),
        ("Người nhận", 18),
    ]
    file = tempfile.TemporaryFile()  # noqa: SIM115 (FileResponse tự đóng)
    with workbook(file) as book:
        add_table(
            book,
            "Sự cố",
            columns,
            (
                (
                    row.title,
                    row.site and row.site.name,
                    row.get_level_display(),
                    row.started_at,
                    row.ended_at,
                    round(row.lasted / 60),
                    row.acked_at,
                    row.acked_by and row.acked_by.get_username(),
                )
                for row in rows
            ),
        )
    file.seek(0)
    name = f"su-co-{timezone.localdate():%Y-%m-%d}.xlsx"
    return FileResponse(file, as_attachment=True, filename=name)


def _incident(pk):
    return get_object_or_404(
        Incident.objects.select_related("site", "device__site", "acked_by", "task"), pk=pk
    )


def _strip(incident):
    """Kết nối trong 24 giờ, mỗi ô 30 phút: tốt, có lúc mất, mất, không có số liệu."""
    end = int(time.time()) // HALF_HOUR * HALF_HOUR + HALF_HOUR
    start = end - 47 * HALF_HOUR
    chosen = f'eve:reachable:bool{{device="{incident.device_id}"}}'
    rows = query_range(f"avg_over_time({chosen}[30m])", start, end, HALF_HOUR)
    values = rows[0][1] if rows else {}

    def look(value):
        if value is None:
            return "none"
        return "good" if value >= 1 else "bad" if value <= 0 else "part"

    return [look(values.get(moment)) for moment in range(start, end + 1, HALF_HOUR)]


def _around(incident):
    """Các thiết bị khác cùng địa điểm ra sao, để khoanh vùng lỗi."""
    online = status.reachable()
    rows = Monitor.objects.running().filter(device__site=incident.site_id).select_related("device")
    others = [row for row in rows if row.device_id != incident.device_id]
    gateways = [row for row in others if row.is_gateway]
    rest = [row for row in others if not row.is_gateway]
    return {
        "gateways": [(row.device, online.get(row.device_id)) for row in gateways],
        "rest": len(rest),
        "rest_online": sum(bool(online.get(row.device_id)) for row in rest),
    }


def _entered(incident):
    """Ai đã vào, đã sửa quanh lúc đó. Việc do chính EveSystem làm thì không kể."""
    end = (incident.ended_at or timezone.now()) + HOUR
    rows = incident.device.seen.filter(at__range=(incident.started_at - HOUR, end), is_own=False)
    return rows.order_by("-at", "-id")[:10]


def _live(incident):
    context = {"incident": incident, "events": incident.events.select_related("user")}
    if incident.kind in (Kind.LOST, Kind.SITE) and incident.device:
        try:
            context |= {"strip": _strip(incident), "around": _around(incident)}
        except PrometheusDown:
            context["down"] = True
    if incident.is_open and not incident.acked_at:
        context["remind_at"] = incident.remind_at
    if incident.device:
        tasks = incident.device.tasks.with_day().kept().filter(closed_at__isnull=False)
        context["log_url"] = logs.around(incident.device_id, incident.started_at)
        if incident.kind == Kind.ACCESS:
            context["entered"] = _entered(incident)
        context["last_task"] = tasks.order_by("-day", "-id").first()
    return context


@never_cache
@require_safe
def incident_detail(request, pk):
    incident = _incident(pk)
    request.access.at(incident.site_id)
    context = _live(incident) | {"spot": spot(incident, request.user)[1]}
    if incident.flows and incident.is_open:
        context["fixes"] = fixes(incident, request.user)
    if incident.kind in (Kind.CPU, Kind.RAM, Kind.DISK) and incident.device:
        context["chart"] = charts.CHARTS[incident.kind]
        context["period"] = charts.DAY
    return render(request, "alerts/incident_detail.html", context)


@never_cache
@require_safe
def incident_spot(request, pk):
    """Bấm vào cảnh báo: mở đúng trang, đúng dòng đang lỗi."""
    incident = _incident(pk)
    url = spot(incident, request.user)[0]
    return redirect(url if url == incident.get_absolute_url() else carry(url, incident))


@data_page
def incident_culprits(request, pk):
    """Máy nào làm lưu lượng tăng, tra nhật ký tường lửa. Tải sau vì có thể mất vài giây."""
    incident = get_object_or_404(Incident, pk=pk, kind=Kind.FLOW)
    context = {"incident": incident, "start": incident.started_at}
    context["end"] = culprits.window(incident)[1]
    try:
        context["hosts"] = culprits.hosts(incident)
        context["has_firewall"] = bool(culprits.firewalls(incident.site_id))
    except store.StoreDown:
        context["problem"] = "Không hỏi được kho nhật ký. Kiểm tra container nhat-ky."
    except store.TooWide:
        context["problem"] = "Nhật ký quá nhiều nên tìm chưa xong, thử lại sau ít phút."
    return render(request, "alerts/culprits.html", context)


@require_POST
def incident_normal(request, pk):
    """Lưu lượng này là việc bình thường: nhớ mức hiện tại của các cổng để không báo lại."""
    incident = get_object_or_404(Incident, pk=pk, kind=Kind.FLOW)
    now = timezone.now()
    with transaction.atomic():
        text = f"Không báo nữa: {incident}"
        request.access.spend("tg", request.path, text, incident.site_id)
        for row in incident.flows:
            if Device.objects.filter(pk=row["device"]).exists():
                NormalFlow.objects.create(
                    device_id=row["device"],
                    port=row["port"],
                    way=row["way"],
                    bps=row["bps"],
                    at=now,
                    by=request.user,
                )
        incident.tell(Event.ACKED, "đánh dấu là lưu lượng bình thường", at=now, user=request.user)
    text = "Đã ghi nhận là bình thường. Lên tới mức này thì không báo nữa."
    messages.success(request, text)
    return redirect(incident)


@data_page
def incident_live(request, pk):
    return render(request, "alerts/incident_live.html", _live(_incident(pk)))


@require_POST
def incident_ack(request, pk):
    """Nhận sự cố để ngừng nhắc, hoặc bỏ nhận khi gửi kèm bo=1."""
    now = timezone.now()
    with transaction.atomic():
        # Khoá dòng này lại, bộ xét cảnh báo có thể đang ghi cùng lúc.
        incident = get_object_or_404(Incident.objects.select_for_update(), pk=pk)
        give_up = request.POST.get("bo") == "1"
        if not incident.is_open:
            messages.warning(request, "Sự cố đã hết, không cần nhận nữa.")
        elif give_up and incident.acked_at:
            incident.acked_at = incident.acked_by = None
            notify.unacked(incident, now)
            _save_ack(request, incident, Event.UNACKED, "đã bỏ nhận, tiếp tục nhắc", now)
            messages.success(request, "Đã bỏ nhận. EveSystem sẽ nhắc lại sau 30 phút.")
        elif not give_up and not incident.acked_at:
            incident.acked_at, incident.acked_by = now, request.user
            notify.acked(incident)
            note = " ".join(nfc(request.POST.get("ghi-chu", "")).replace("\0", "").split())[:300]
            text = "đã nhận, ngừng nhắc" + (f". Ghi chú: {note}" if note else "")
            _save_ack(request, incident, Event.ACKED, text, now)
            messages.success(request, "Đã nhận. EveSystem không nhắc lại sự cố này nữa.")
    if "nhanh" in request.POST:
        # Bấm trong bảng cảnh báo: trang tự làm mới, không tải lại nên không cần dòng thông báo.
        list(messages.get_messages(request))
        return HttpResponse(status=204)
    back = request.POST.get("ve-trang", "")
    if back.startswith("/") and url_has_allowed_host_and_scheme(back, allowed_hosts=None):
        return redirect(back)
    if request.POST.get("ve") == "danh-sach":
        return redirect("su-co")
    return redirect(incident)


def _save_ack(request, incident, kind, text, now):
    incident.save(update_fields=["acked_at", "acked_by", "reminders", "remind_at"])
    incident.tell(kind, f"{request.user.get_username()} {text}", at=now, user=request.user)
    what = "Nhận" if kind == Event.ACKED else "Bỏ nhận"
    record(AuditEvent.Action.UPDATE, f"{what} sự cố {incident.pk}: {incident.title}", obj=incident)


# Bảng cảnh báo


@data_page
def alert_panel(request):
    """Mọi sự cố đang mở, kèm hướng xử lý của sự cố đang chọn."""
    rows = list(Incident.objects.open().urgent_first().select_related("site", "device", "acked_by"))
    wanted = id_param(request, "chon")
    chosen = next((row for row in rows if row.pk == wanted), rows[0] if rows else None)
    context = {
        "rows": rows,
        "chosen": chosen,
        "only_critical": PopUp.objects.filter(user=request.user, only_critical=True).exists(),
        "ended": Incident.objects.exclude(ended_at=None).order_by("-ended_at").first(),
    }
    if chosen:
        context |= {
            "spot": spot(chosen, request.user)[1],
            "facts": advice.facts(chosen),
            "steps": advice.steps(chosen),
            "changes": advice.nearby_changes(chosen),
        }
    return render(request, "alerts/panel.html", context)


@data_page
def alert_feed(request):
    """Trang nào cũng hỏi địa chỉ này 15 giây một lần để biết có cảnh báo mới."""
    rows = list(Incident.objects.open().urgent_first().select_related("site", "device"))
    only_critical = PopUp.objects.filter(user=request.user, only_critical=True).exists()
    waiting = [row for row in unclaimed(rows) if row.is_critical or not only_critical]
    return JsonResponse(
        {
            "open": len(rows),
            "critical": sum(row.is_critical for row in rows),
            "waiting": [
                {
                    "id": row.pk,
                    "title": row.title,
                    "critical": row.is_critical,
                    "level": row.get_level_display(),
                    "place": row.site.name if row.site and row.kind != Kind.SITE else "",
                    "at": f"{timezone.localtime(row.started_at):%H:%M}",
                    "first": advice.steps(row)[0],
                    "ack": row.needs_ack,
                }
                for row in waiting
            ],
        }
    )


@require_POST
def alert_choice(request):
    only = request.POST.get("chi-khan-cap") == "1"
    PopUp.objects.update_or_create(user=request.user, defaults={"only_critical": only})
    return HttpResponse(status=204)


# Ngưỡng


@never_cache
@require_http_methods(["GET", "POST"])
def threshold_list(request):
    form = SettingsForm(request.POST or None, instance=AlertSettings.load())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Đã lưu ngưỡng mặc định, áp dụng trong 15 giây.")
        return redirect("nguong")
    rows = DeviceThreshold.objects.select_related("device__site")
    return render(request, "alerts/threshold_list.html", {"form": form, "rows": rows})


@require_POST
def threshold_reset(request):
    AlertSettings(pk=1).save()
    messages.success(request, "Đã trả ngưỡng mặc định về giá trị ban đầu.")
    return redirect("nguong")


@never_cache
@require_http_methods(["GET", "POST"])
def threshold_edit(request, pk=None):
    row = get_object_or_404(DeviceThreshold, pk=pk) if pk else None
    first = {"device": id_param(request, "thiet-bi"), "metric": "cpu"}
    form = ThresholdForm(request.POST or None, instance=row, initial=None if row else first)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error(None, "Thiết bị này đã có ngưỡng riêng cho số liệu này")
        else:
            messages.success(request, f"Đã lưu ngưỡng riêng của {saved.device}.")
            return redirect("nguong")
    return render(request, "alerts/threshold_form.html", {"form": form, "row": row})


@require_POST
def threshold_delete(request, pk):
    row = get_object_or_404(DeviceThreshold.objects.select_related("device"), pk=pk)
    row.delete()
    messages.success(request, f"{row.device} dùng lại ngưỡng mặc định.")
    return redirect("nguong")


# Giờ bảo trì


@never_cache
@require_http_methods(["GET", "POST"])
def maintenance_list(request):
    now = timezone.now()
    device = id_param(request, "thiet-bi")
    start = timezone.localtime(now).replace(second=0, microsecond=0)
    first = {
        "target": f"d-{device}" if device else "",
        "starts_at": start,
        "ends_at": start + timedelta(hours=2),
    }
    form = MaintenanceForm(request.POST or None, initial=first)
    if request.method == "POST" and form.is_valid():
        row = form.instance
        row.by, site_id = request.user, row.device.site_id if row.device else row.site_id
        times = f"{row.starts_at:%Y%m%d%H%M}-{row.ends_at:%Y%m%d%H%M}"
        target = f"{request.path}?dat={row.device_id or 0}-{row.site_id or 0}-{times}"
        with transaction.atomic():
            request.access.spend("tg", target, f"Đặt giờ bảo trì: {row}", site_id)
            row = form.save()
        messages.success(request, f"Đã đặt giờ bảo trì: {row}.")
        return redirect("bao-tri")
    rows = Maintenance.objects.select_related("device", "site").annotate(silent=Count("incidents"))
    context = {
        "form": form,
        "coming": rows.filter(ends_at__gt=now),
        "past": rows.filter(ends_at__lte=now).order_by("-ends_at")[:PER_PAGE],
    }
    return render(request, "alerts/maintenance_list.html", context)


@require_POST
def maintenance_stop(request, pk):
    """Đang bảo trì thì kết thúc ngay, chưa tới giờ thì huỷ."""
    row = get_object_or_404(Maintenance.objects.select_related("device", "site"), pk=pk)
    request.access.require_own("bi", row.device.site_id if row.device else row.site_id, row.by)
    now = timezone.now()
    if row.starts_at > now:
        row.delete()
        messages.success(request, f"Đã huỷ giờ bảo trì: {row}.")
    elif row.ends_at > now:
        row.ends_at = now
        row.save()
        messages.success(request, f"Đã kết thúc bảo trì: {row}. Sự cố còn mở được gửi tin ngay.")
    return redirect("bao-tri")
