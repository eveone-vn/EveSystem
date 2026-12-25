"""Số liệu cho trang Tổng quan: hàng ô tóm tắt, từng khối của Bàn điều hành.

Desk đọc mỗi loại số liệu một lần rồi dùng cho mọi phần của cùng một lần gọi.
"""

import time
from dataclasses import dataclass
from datetime import timedelta
from functools import cached_property

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from alerts.models import Incident, Kind, Level, Maintenance
from alerts.thresholds import Thresholds
from audit.alerts import login_alert
from audit.models import AuditEvent
from backups.models import BackupJob
from backups.week import days, nights
from changes.models import Change
from configs.models import ConfigRun
from core import backup
from core.jobs import worker_alive
from diagram.models import InternetLine, Link, port_key
from expiry.items import due_soon
from inventory.models import Device
from journal.models import Entry
from logs import store
from logs.views import owners
from security.models import Finding, State
from security.models import Level as Risk
from work.models import Task

from . import pathmap, status
from .charts import busiest_port, scale_of
from .models import Monitor
from .prometheus import query, query_range

ROWS = 5
HALF_HOUR = 1800
SPOTS = 48
STORES = (Device.Kind.STORAGE,)
SERVERS = (Device.Kind.SERVER, Device.Kind.VM)
# Sự cố về dung lượng, ổ cứng nằm ở ô Lưu trữ dù xảy ra trên máy chủ hay NAS.
STORE_TROUBLE = (Kind.DISK, Kind.STORAGE)


@dataclass
class Tile:
    key: str
    title: str
    icon: str
    url: str
    value: str
    unit: str = ""
    text: str = ""
    # ok, warning, danger. Trống là chưa có gì để kết luận.
    level: str = ""


def _color(incident):
    return "danger" if incident.level == Level.CRITICAL else "warning"


def _vpn(name):
    """Tên đường VPN, FortiGate ghi kèm tên phase 2 sau dấu gạch."""
    name = name.partition(" / ")[0]
    return name if name.upper().startswith("VPN") else f"VPN {name}"


class Desk:
    """site None là mọi địa điểm."""

    def __init__(self, user, site=None):
        self.user, self.site = user, site
        self.now = timezone.now()
        self.today = timezone.localdate(self.now)

    @cached_property
    def devices(self):
        rows = status.watched()
        if self.site:
            rows = {key: row for key, row in rows.items() if row.site_id == self.site.pk}
        return rows

    @cached_property
    def online(self):
        return status.reachable()

    @cached_property
    def incidents(self):
        rows = Incident.objects.open().urgent_first()
        if self.site:
            # Mất số liệu, mất mọi địa điểm không gắn với nơi nào nên lúc nào cũng hiện.
            rows = rows.filter(Q(site=self.site) | Q(site=None))
        return list(rows.select_related("site", "device", "acked_by"))

    @cached_property
    def gateways(self):
        rows = (
            Monitor.objects.running()
            .filter(is_gateway=True, device__in=self.devices)
            .select_related("device__site")
            # Địa điểm có nhiều thiết bị nhất thường là trụ sở.
            .annotate(size=Count("device__site__devices"))
            .order_by("-size", "device__site__name")
        )
        return [row.device for row in rows]

    def _mine(self, expression):
        """Chỉ số liệu của thiết bị đang giám sát trong phạm vi đang xem."""
        return [row for row in query(expression) if row.device_id in self.devices]

    # Hàng ô tóm tắt

    def tiles(self):
        rows = [
            self._alerts(),
            self._group("mang", "Mạng nội bộ", "switch", reverse("so-do"), self._is_network),
            self._internet(),
            self._group(
                "may-chu",
                "Máy chủ",
                "server",
                f"{reverse('thiet-bi')}?loai=server",
                lambda device: device.kind in SERVERS,
            ),
            self._storage(),
            self._backup(),
        ]
        return [*rows, self._risk()] if self.user.is_superuser else rows

    def blind_tiles(self):
        """Không đọc được số liệu: ô Cảnh báo lấy từ cơ sở dữ liệu nên vẫn phải còn."""
        return [self._alerts()]

    @staticmethod
    def _is_network(device):
        return device.kind not in (*SERVERS, *STORES)

    def _alerts(self):
        rows = self.incidents
        critical = sum(row.is_critical for row in rows)
        parts = [
            f"{count} {name}"
            for count, name in ((critical, "Khẩn cấp"), (len(rows) - critical, "Cảnh báo"))
            if count
        ]
        level = "danger" if critical else "warning" if rows else "ok"
        text = ", ".join(parts) or "Không có sự cố nào"
        return Tile(
            "canh-bao", "Cảnh báo", "incident", reverse("su-co"), len(rows), "đang mở", text, level
        )

    def _group(self, key, title, icon, url, wanted):
        devices = {pk: row for pk, row in self.devices.items() if wanted(row)}
        online = sum(bool(self.online.get(pk)) for pk in devices)
        lost = [row for pk, row in devices.items() if self.online.get(pk) is False]
        tile = Tile(key, title, icon, url, online, f"/ {len(devices)} thiết bị")
        troubles = [
            row
            for row in self.incidents
            if row.device_id in devices and row.kind not in STORE_TROUBLE
        ]
        if not devices:
            tile.value, tile.unit, tile.text = "0", "thiết bị", "Chưa giám sát thiết bị nào"
        elif lost:
            tile.level = "danger"
            tile.text = (
                f"{lost[0].name} mất kết nối"
                if len(lost) == 1
                else f"{len(lost)} thiết bị mất kết nối"
            )
        elif troubles:
            tile.level, tile.text = _color(troubles[0]), troubles[0].title
        elif online < len(devices):
            tile.text = f"{len(devices) - online} thiết bị chưa có số liệu"
        else:
            tile.level, tile.text = "ok", "Tất cả đang kết nối"
        return tile

    def _internet(self):
        tile = Tile("internet", "Internet, VPN", "internet", reverse("so-do-dia-diem"), "0", "")
        if not self.gateways:
            tile.unit, tile.text = "đường truyền", "Chưa chọn thiết bị cửa ngõ"
            return tile
        main = self.gateways[0]
        if port := busiest_port(main.pk):
            chosen = f'device="{main.pk}"'
            rows = query(f"eve:port:in_bps{{{chosen}}}")
            now = next((row.value for row in rows if row.labels.get("port") == port), 0)
            divide, unit = scale_of(now)
            tile.value, tile.unit = f"{now / divide:.0f}", unit
        vpns = self._mine("eve:vpn:up")
        cut = [row for row in vpns if not row.value]
        dead = [row for row in self.gateways if self.online.get(row.pk) is False]
        lines = [name for name, is_up in self._lines().items() if is_up is False]
        if dead:
            tile.level, tile.text = "danger", f"{dead[0].name} mất kết nối"
        elif lines:
            tile.level, tile.text = "danger", f"Đường {lines[0]} đang đứt"
        elif cut:
            name = _vpn(cut[0].labels["name"])
            text = f"{name} đang ngắt" if len(cut) == 1 else f"{len(cut)} VPN đang ngắt"
            tile.level, tile.text = "danger", text
        else:
            delay = next(
                (r.value for r in self._mine("eve:latency:ms") if r.device_id == main.pk), 0
            )
            parts = [f"{len(vpns)} VPN đều nối" if vpns else ""]
            parts.append(f"trả lời {delay:.0f} ms" if delay else "")
            tile.level = "ok"
            text = ", ".join(part for part in parts if part) or "Đang kết nối"
            tile.text = text[0].upper() + text[1:]
        return tile

    def _lines(self):
        """{tên đường Internet: còn tín hiệu không}. Không khớp cổng nào thì là None."""
        lines = InternetLine.objects.filter(device__in=self.devices).exclude(port="")
        rows = list(lines)
        if not rows:
            return {}
        ports = {
            (row.device_id, port_key(row.labels["port"])): row.value > 0
            for row in self._mine("eve:port:up")
        }
        return {row.name: ports.get((row.device_id, port_key(row.port))) for row in rows}

    @cached_property
    def _disks(self):
        return status.fullest_disks(None, self.devices, with_forecast=False)

    def _storage(self):
        url = f"{reverse('thiet-bi')}?loai=storage"
        tile = Tile("luu-tru", "Lưu trữ", "storage", url, "0", "ổ đĩa", "Chưa có số liệu ổ đĩa")
        disks = self._disks
        if disks:
            full = [disk for disk in disks if disk.level]
            tile.value, tile.unit = disks[0].shown, "% cao nhất"
            tile.level = disks[0].level or "ok"
            tile.text = f"{len(full)} ổ vượt ngưỡng" if full else "Dung lượng đang an toàn"
        lost = [
            row
            for pk, row in self.devices.items()
            if row.kind in STORES and self.online.get(pk) is False
        ]
        broken = [row for row in self.incidents if row.kind == Kind.STORAGE]
        if lost:
            tile.level, tile.text = "danger", f"{lost[0].name} mất kết nối"
        elif broken:
            tile.level, tile.text = "danger", broken[0].title
        return tile

    @cached_property
    def _jobs(self):
        rows = BackupJob.objects.watched().select_related("source__device")
        if self.site:
            rows = rows.filter(source__device__site=self.site)
        rows = list(rows)
        for row in rows:
            row.late = row.is_late(self.now)
        # Job có vấn đề đứng trước.
        return sorted(rows, key=lambda row: (row.is_ok and not row.late, row.name.lower()))

    def _backup(self):
        tile = Tile("backup", "Backup", "backupsrv", reverse("backup"), "0", "job")
        jobs = self._jobs
        if not jobs:
            tile.text = "Chưa có job nào báo kết quả"
            return tile
        bad = [row for row in jobs if row.late or not row.is_ok]
        tile.value, tile.unit = len(jobs) - len(bad), f"/ {len(jobs)} đạt"
        failed = any(row.last_state == BackupJob.State.FAILED for row in bad)
        tile.level = "danger" if failed else "warning" if bad else "ok"
        tile.text = f"{len(bad)} job cần xem lại" if bad else "Mọi job đều đạt"
        return tile

    @cached_property
    def _findings(self):
        rows = Finding.objects.filter(state__in=(State.OPEN, State.WAITING))
        if self.site:
            rows = rows.filter(Q(device__site=self.site) | Q(device=None))
        return rows

    @cached_property
    def _risks(self):
        found = self._findings.order_by().values_list("level").annotate(Count("pk"))
        counts = dict(found.values_list("level", "pk__count"))
        return {level: counts.get(level, 0) for level in Risk.values}

    def _risk(self):
        counts = self._risks
        total = sum(counts.values())
        tile = Tile("bao-mat", "Bảo mật", "security", reverse("bao-mat"), total, "phát hiện")
        if counts[Risk.CRITICAL]:
            tile.level, tile.text = "danger", f"{counts[Risk.CRITICAL]} mục Nghiêm trọng"
        elif counts[Risk.HIGH]:
            tile.level, tile.text = "warning", f"{counts[Risk.HIGH]} mục mức Cao"
        else:
            tile.level = "ok"
            tile.text = "Không có mục Cao trở lên" if total else "Không còn mục nào"
        return tile

    # Từng khối. Mỗi hàm trả về nội dung cho templates/monitor/blocks/<tên>.html.

    def queue(self):
        """Sự cố cần xử lý, sự cố vừa hết, bảo trì sắp tới, việc của chính EveSystem."""
        ended = Incident.objects.filter(ended_at__date=self.today).order_by("-ended_at")
        coming = Maintenance.objects.filter(
            ends_at__gt=self.now, starts_at__lt=self.now + timedelta(days=1)
        )
        if self.site:
            ended = ended.filter(Q(site=self.site) | Q(site=None))
            coming = coming.filter(Q(site=self.site) | Q(device__site=self.site))
        return {
            "rows": self.incidents[:ROWS],
            "total": len(self.incidents),
            "more": len(self.incidents) - ROWS,
            "ended": ended.first(),
            "ended_count": ended.count(),
            "coming": coming.select_related("device", "site").order_by("starts_at").first(),
            "now": self.now,
            "worker": worker_alive(),
            "login_alert": login_alert(self.user),
            "backup": backup.status(),
        }

    def path(self):
        return {"map": pathmap.build(self)}

    def places(self):
        return {"rows": status.by_site(self.devices)}

    def day(self):
        """Kết nối 24 giờ: từng địa điểm, từng đường Internet, từng VPN. Mỗi ô 30 phút."""
        end = int(time.time()) // HALF_HOUR * HALF_HOUR + HALF_HOUR
        moments = [end - back * HALF_HOUR for back in range(SPOTS - 1, -1, -1)]

        def read(metric):
            # reachable là 0 hoặc 1 nên trung bình 30 phút là phần thời gian có kết nối.
            rows = query_range(f"avg_over_time({metric}[30m])", moments[0], moments[-1], HALF_HOUR)
            return [
                (int(labels["device"]), labels, values)
                for labels, values in rows
                if int(labels["device"]) in self.devices
            ]

        gateways = {row.site_id: row.pk for row in reversed(self.gateways)}
        sites = {}
        for key, _, values in read("eve:reachable:bool"):
            site = self.devices[key].site
            # Có cửa ngõ thì cửa ngõ nói thay cho cả địa điểm.
            if gateways.get(site.pk, key) == key:
                sites.setdefault(site, []).append(values)
        rows = [
            _spots(site.name, moments, found)
            for site, found in sorted(sites.items(), key=lambda row: row[0].name)
        ]
        lines = InternetLine.objects.filter(device__in=self.devices).exclude(port="")
        if names := {(row.device_id, port_key(row.port)): row.name for row in lines}:
            for key, labels, values in read("eve:port:up"):
                if name := names.get((key, port_key(labels["port"]))):
                    rows.append(_spots(name, moments, [values]))
        for _, labels, values in read("eve:vpn:up"):
            rows.append(_spots(_vpn(labels["name"]), moments, [values]))
        return {"rows": rows[:8]}

    def load(self):
        """Thiết bị tải cao nhất, xét cả CPU lẫn RAM."""
        limits = Thresholds()
        found = {}
        for metric in ("cpu", "ram"):
            for row in self._mine(f"eve:{metric}:percent"):
                limit = limits.percent(metric, row.device_id)
                level = "danger" if row.value >= 90 else "warning" if row.value > limit else ""
                found.setdefault(row.device_id, {})[metric] = {"value": row.value, "level": level}
        rows = [{"device": self.devices[key]} | numbers for key, numbers in found.items()]
        rows.sort(key=lambda row: -max(row[m]["value"] for m in ("cpu", "ram") if m in row))
        return {"rows": rows[: ROWS + 1]}

    def _top(self, metric):
        rows = [(self.devices[row.device_id], row.value) for row in self._mine(metric)]
        return {"rows": sorted(rows, key=lambda row: -row[1])[:ROWS]}

    def cpu(self):
        return self._top("eve:cpu:percent")

    def ram(self):
        return self._top("eve:ram:percent")

    def disks(self):
        return {"rows": status.fullest_disks(ROWS - 1, self.devices)}

    def hardware(self):
        hottest = {}
        for row in self._mine("eve:temperature:celsius"):
            if row.value > hottest.get(row.device_id, (-1,))[0]:
                hottest[row.device_id] = (row.value, row.labels.get("name", ""))
        warm = sorted(
            ((self.devices[key], value, name) for key, (value, name) in hottest.items()),
            key=lambda row: -row[1],
        )
        # Một máy hỏng nhiều bộ phận cùng lúc thì gộp một dòng.
        broken = {}
        for row in status.broken_parts():
            if row["device"].pk in self.devices:
                one = broken.setdefault(row["device"].pk, row | {"parts": []})
                one["parts"].append(f"{row['part']} {row['name']}".strip())
        broken = list(broken.values())
        fine = len(self._mine("eve:hardware:state == 0"))
        return {
            "warm": warm[:3],
            "rows": broken[:2],
            "more": len(broken) - 2,
            "fine": fine,
            "is_empty": not (warm or broken or fine),
        }

    def week(self):
        """Backup 7 ngày: job trên NAS, thêm một hàng cho cấu hình thiết bị mạng."""
        jobs = self._jobs[: ROWS + 1]
        nights(jobs, self.today)
        return {"days": days(self.today), "jobs": jobs, "configs": self._config_nights()}

    def _config_nights(self):
        shown = days(self.today)
        runs = ConfigRun.objects.filter(
            what=ConfigRun.What.CONFIG,
            why__in=(ConfigRun.Why.NIGHT, ConfigRun.Why.ALL),
            done_at__date__gte=shown[0],
        )
        if self.site:
            runs = runs.filter(device__site=self.site)
        # Trong ngày thử lại nhiều lần thì lần cuối của từng thiết bị mới là kết quả.
        last = {}
        for device, done, result in runs.order_by("done_at").values_list(
            "device", "done_at", "result"
        ):
            last.setdefault(timezone.localdate(done), {})[device] = result
        if not last:
            return []
        rows = []
        for day in shown:
            results = list(last.get(day, {}).values())
            bad = results.count(ConfigRun.Result.ERROR)
            state = "none" if not results else "failed" if bad == len(results) else "partial"
            rows.append(
                {
                    "day": day,
                    "state": "ok" if results and not bad else state,
                    "text": f"{len(results) - bad} trên {len(results)} thiết bị đạt"
                    if results
                    else "không chạy",
                }
            )
        return rows

    def changes(self):
        """Phiếu làm trong 24 giờ tới, các lần cấu hình vừa đổi."""
        entries = Entry.objects.select_related("device", "change", "user").defer("rows", "search")
        coming = Change.objects.filter(
            closed_at=None,
            cancel_reason="",
            plan_end__gt=self.now,
            plan_start__lt=self.now + timedelta(days=1),
        )
        if self.site:
            entries = entries.filter(device__site=self.site)
            coming = coming.filter(devices__site=self.site).distinct()
        coming = list(coming.order_by("plan_start")[:2])
        return {
            "coming": coming,
            "rows": entries[: ROWS - len(coming)],
            "unexplained": entries.unexplained().count(),
            "today": self.today,
        }

    def todo(self):
        rows = Task.objects.filter(
            closed_at=None, assignee=self.user, due_on__lte=self.today
        ).select_related("device")
        if self.site:
            rows = rows.filter(Q(site=self.site) | Q(site=None))
        total = rows.count()
        rows = list(rows.order_by("due_on", "-is_started", "id")[: ROWS - 1])
        for row in rows:
            row.late = (self.today - row.due_on).days
        return {"rows": rows, "more": total - len(rows), "today": self.today}

    def logs(self):
        """Nhật ký mức Cảnh báo trở lên theo giờ, 24 giờ gần nhất."""
        end = self.now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        hours = [end - timedelta(hours=back) for back in range(24, 0, -1)]
        whose = owners()
        addresses = None
        if self.site:
            addresses = tuple(ip for ip, row in whose.items() if row.site_id == self.site.pk)
            if not addresses:
                return {"hours": []}
        look = {"start": store.stamp(hours[0]), "end": store.stamp(end), "addresses": addresses}
        errors = store.per_hour(store.Look(level="loi", **look))
        every = store.per_hour(store.Look(level="canh-bao", **look))
        loud = store.loudest(store.Look(level="canh-bao", **look), 3)
        counts = [(hour, every.get(hour, 0), errors.get(hour, 0)) for hour in hours]
        most = max(total for _, total, _ in counts)
        return {
            "hours": _columns(counts, most),
            "most": most,
            "total": sum(total for _, total, _ in counts),
            "errors": sum(bad for *_, bad in counts),
            "loud": [(whose.get(ip), ip, count) for ip, count in loud],
        }

    def security(self):
        weights = [(level, label, self._risks[level]) for level, label in Risk.choices]
        since = self.now - timedelta(days=1)
        action = AuditEvent.Action
        return {
            "counts": weights,
            "total": sum(self._risks.values()),
            "rows": self._findings.select_related("device")
            .by_level()
            .order_by("weight", "due_on")[:2],
            "failed": AuditEvent.objects.filter(
                at__gte=since, action__in=(action.LOGIN_FAILED, action.LOCKED)
            ).count(),
        }

    def expiry(self):
        found = due_soon(self.today)
        if self.site:
            found = [row for row in found if row.site is None or row.site.pk == self.site.pk]
        # Mục đã hết hạn từ lâu không được che mất mục còn vài ngày.
        coming = [row for row in found if row.left >= 0]
        past = [row for row in found if row.left < 0]
        rows = [*coming, *past][:ROWS]
        return {"rows": rows, "more": len(found) - len(rows), "past": len(past)}


def _spots(name, moments, found):
    """Một hàng: màu của từng ô 30 phút, phần trăm thời gian có kết nối."""
    spots, known = [], []
    for moment in moments:
        values = [row[moment] for row in found if moment in row]
        value = sum(values) / len(values) if values else None
        if value is None:
            look, text = "none", "không có số liệu"
        else:
            known.append(value)
            look = "good" if value >= 0.999 else "bad" if value <= 0.001 else "part"
            text = {"good": "tốt", "bad": "mất kết nối"}.get(look, f"có {value:.0%} thời gian")
        spots.append({"look": look, "text": text, "at": moment})
    percent = 100 * sum(known) / len(known) if known else None
    return {"name": name, "spots": spots, "percent": percent}


# Hình cột vẽ trong khung 360 x 160, chừa 34 bên trái cho số, 22 bên dưới cho giờ.
LOG_LEFT, LOG_TOP, LOG_BOTTOM, LOG_STEP = 34, 10, 136, 13.6


def _columns(counts, most):
    high = (LOG_BOTTOM - LOG_TOP) / max(most, 4)
    rows = []
    for index, (hour, total, bad) in enumerate(counts):
        warn = total - bad
        rows.append(
            {
                "hour": hour,
                "total": total,
                "bad": bad,
                "warn": warn,
                "x": round(LOG_LEFT + index * LOG_STEP, 1),
                "warn_y": round(LOG_BOTTOM - warn * high, 1),
                "warn_h": round(warn * high, 1),
                "bad_y": round(LOG_BOTTOM - total * high - (1 if warn and bad else 0), 1),
                "bad_h": round(bad * high, 1),
            }
        )
    return rows


def missing(user):
    """Khối chưa có gì để hiện: chưa khai báo phần đó hoặc tài khoản không được xem."""
    checks = {
        "week": BackupJob.objects.watched().exists() or ConfigRun.objects.exists(),
        "path": Link.objects.shown().exists(),
        "security": user.is_superuser and Finding.objects.exists(),
        "changes": user.is_superuser and (Entry.objects.exists() or Change.objects.exists()),
        "logs": user.is_superuser,
    }
    return {kind for kind, is_there in checks.items() if not is_there}


def age():
    """Số liệu gần nhất cách đây bao nhiêu giây. None là chưa từng có số liệu."""
    newest = 'max(timestamp(up{job=~"snmp|agent|ket-noi"}))'
    rows = query(newest)
    if not rows:
        rows = query('max(max_over_time(timestamp(up{job=~"snmp|agent|ket-noi"})[1d:1m]))')
    return max(0, time.time() - rows[0].value) if rows else None
