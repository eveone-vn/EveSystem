"""So số liệu với ngưỡng: đang có sự cố nào, sự cố nào đã hết."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from monitor import infra, pace
from monitor.charts import natural, readable
from monitor.models import Monitor
from monitor.status import PARTS
from monitor.templatetags.so_lieu import bps, khoang
from wall.hide import without_address

from . import flows
from .models import OWN_RULES, Incident, Kind, Level
from .quiet import Quiet
from .snapshot import EVERY, JUST_BOOTED, UNREAD_AFTER, Snapshot
from .thresholds import Thresholds

# Hỏng thì có nguy cơ mất dữ liệu nên gộp thành một sự cố, luôn là Khẩn cấp.
STORAGE_PARTS = {"disk", "disk-health", "raid"}
# Giảm xuống dưới ngưỡng thêm chừng này mới tính là hết, để không báo đi báo lại quanh ngưỡng.
DISK_MARGIN = 2
# Dự báo đầy trong chừng này ngày thì báo, xa hơn FULL_CALM mới tính là hết.
UPS_MARGIN = 5
# Còn chừng này của ngưỡng mới tính là hết.
PORT_CALM = 0.8
FULL_SOON = 14
FULL_CALM = 21
BROKEN = 2
VPN_SINCE = timedelta(minutes=2)
UPS_SINCE = timedelta(minutes=1)
# Ngưỡng mất kết nối dài nhất đặt được, cộng thêm một ít.
LONGEST = timedelta(hours=1, minutes=5)


@dataclass
class Finding:
    kind: str
    level: str
    title: str
    device: object = None
    site: object = None
    item: str = ""
    parts: tuple = ()
    behind: int = 0
    flows: tuple = ()
    # Bắt đầu trước lúc phát hiện bao lâu.
    since: timedelta = timedelta(0)

    @property
    def device_id(self):
        return self.device and self.device.pk

    @property
    def site_id(self):
        return self.site and self.site.pk

    @property
    def key(self):
        return (self.kind, self.device_id, self.site_id, self.item)


class Review:
    """Một lượt xét. findings là các sự cố đang có, state_of cho biết sự cố cũ còn hay hết."""

    def __init__(self, now, forecasts):
        """forecasts: {mã thiết bị: {tên ổ đĩa: dự báo}}."""
        self.now = now
        self.forecasts = forecasts
        rows = Monitor.objects.running().select_related("device__site").order_by("device__name")
        self.monitors = {row.device_id: row for row in rows}
        self.thresholds = Thresholds()
        self.lost = {key: self.thresholds.lost(row) for key, row in self.monitors.items()}
        self.every = pace.ping_seconds(rows)
        windows = {seconds for seconds, _ in self.lost.values() if seconds}
        self.data = Snapshot(windows)
        self.open = {
            incident.key: incident
            for incident in Incident.objects.open().exclude(kind__in=OWN_RULES)
        }
        self.findings = {}
        self.flows = flows.read(now) if self.thresholds.default.has_flow else []
        self._connections()
        self._numbers()
        self._flows()
        self._vpns()
        self._ports()
        self._ad()

    def _add(self, **fields):
        finding = Finding(**fields)
        self.findings[finding.key] = finding

    # Kết nối

    def _is_lost(self, monitor):
        seconds, _ = self.lost[monitor.device_id]
        key = monitor.device_id
        return bool(seconds) and self.data.is_lost(key, seconds, self.every[key])

    def _ended(self):
        """Đường mạng thông lại lúc nào: {địa điểm: giờ}, None là mọi địa điểm."""
        rows = Incident.objects.filter(
            kind__in=(Kind.ALL, Kind.SITE), ended_at__gt=self.now - LONGEST
        ).order_by("ended_at")
        return dict(rows.values_list("site_id", "ended_at"))

    def _connections(self):
        sites = defaultdict(list)
        for monitor in self.monitors.values():
            sites[monitor.device.site_id].append(monitor)
        silent = {
            key
            for key, rows in sites.items()
            if not any(self.data.answers(row.device_id) for row in rows)
        }
        self.all_silent = bool(sites) and len(silent) == len(sites)
        known_all = any(kind == Kind.ALL for kind, *_ in self.open)
        if len(sites) > 1 and self.all_silent:
            rows = self.monitors.values()
            if known_all or any(self._is_lost(row) for row in rows):
                self._add(
                    kind=Kind.ALL,
                    level=Level.CRITICAL,
                    title="Không địa điểm nào trả lời",
                    behind=len(self.monitors),
                    since=self._since(rows),
                )
            return
        if known_all:
            # Vừa có nơi trả lời lại. Lượt sau mới xét từng địa điểm, tính từ lúc này.
            return
        ended = self._ended()
        for key, rows in sites.items():
            back = max(filter(None, (ended.get(None), ended.get(key))), default=None)
            self._site(rows, key in silent, back)

    def _waited(self, row, back):
        """Đường mạng vừa thông lại lúc back thì chờ thiết bị được kiểm tra đủ một lượt."""
        seconds = self.lost[row.device_id][0]
        return not back or self.now - back >= timedelta(seconds=seconds + EVERY)

    def _since(self, rows):
        seconds = [self.lost[row.device_id][0] for row in rows if self._is_lost(row)]
        return timedelta(seconds=min(seconds, default=0))

    def _site(self, rows, is_silent, back):
        gateways = [row for row in rows if row.is_gateway and self.lost[row.device_id][0]]
        site_id = rows[0].device.site_id
        if gateways and is_silent:
            # Cửa ngõ chưa đủ thời gian để kết luận thì chờ, không báo từng thiết bị phía sau.
            if all(self._is_lost(row) and self._waited(row, back) for row in gateways):
                gateway = gateways[0].device
                self._add(
                    kind=Kind.SITE,
                    level=Level.CRITICAL,
                    title=f"{gateway.site.name} mất kết nối cả địa điểm",
                    device=gateway,
                    site=gateway.site,
                    behind=len(rows) - len(gateways),
                    since=self._since(gateways),
                )
            return
        if any(kind == Kind.SITE and site == site_id for kind, _, site, _ in self.open):
            # Vừa có thiết bị trả lời lại, chờ hết sự cố của cả địa điểm rồi mới xét từng thiết bị.
            return
        for row in rows:
            seconds, level = self.lost[row.device_id]
            if not self._is_lost(row) or not self._waited(row, back):
                continue
            self._add(
                kind=Kind.LOST,
                level=level,
                title=f"{row.device.name} mất kết nối",
                device=row.device,
                site=row.device.site,
                since=timedelta(seconds=seconds),
            )

    # Số liệu

    def _numbers(self):
        for key, monitor in self.monitors.items():
            for metric in (Kind.CPU, Kind.RAM):
                self._load(monitor.device, metric)
            for disk, percent in self.data.disks.get(key, {}).items():
                self._disk(monitor.device, disk, percent)
            self._hardware(monitor.device, self.data.parts.get(key, {}))
            if ups := self.data.infra.ups.get(key):
                self._ups(monitor.device, ups)
            for scope in self.data.infra.scopes.get(key, []):
                self._dhcp(monitor.device, scope)
            if key in self.data.booted:
                self._reboot(monitor.device, self.data.booted[key])
            # Thiết bị tắt báo mất kết nối, ví dụ máy trạm, thì cũng không báo việc này.
            if key in self.data.unread and self.lost[key][0]:
                self._add(
                    kind=Kind.UNREAD,
                    level=Level.WARNING,
                    title=f"{monitor.device.name} còn kết nối nhưng không đọc được số liệu",
                    device=monitor.device,
                    site=monitor.device.site,
                    since=timedelta(seconds=UNREAD_AFTER),
                )

    def _load(self, device, metric):
        limit = self.thresholds.percent(metric, device.pk)
        is_open = (metric, device.pk, device.site_id, "") in self.open
        if is_open:
            highest = self.data.highest[metric].get(device.pk)
            is_high = highest is not None and highest > limit
        else:
            is_high = self.data.lowest[metric].get(device.pk, 0) > limit
        if is_high:
            self._add(
                kind=metric,
                level=Level.WARNING,
                title=f"{device.name}, {metric.upper()} trên {limit}% liên tục",
                device=device,
                site=device.site,
                since=timedelta(minutes=0 if is_open else 10),
            )

    def _disk(self, device, disk, percent):
        warning, critical = self.thresholds.disk(device.pk)
        old = self.open.get((Kind.DISK, device.pk, device.site_id, disk))
        if old:
            warning -= DISK_MARGIN
            if old.is_critical:
                critical -= DISK_MARGIN
        state = f"đã dùng {int(percent)}%"
        if percent < warning:
            guess = self.forecasts.get(device.pk, {}).get(disk)
            is_muted = warning > 100
            if is_muted or not guess or not guess.days:
                return
            if guess.days > (FULL_CALM if old else FULL_SOON):
                return
            state = f"dự báo đầy ngày {guess.day:%d/%m}"
        self._add(
            kind=Kind.DISK,
            level=Level.CRITICAL if percent >= critical else Level.WARNING,
            title=f"{device.name}, {readable(disk)} {state}",
            device=device,
            site=device.site,
            item=disk,
        )

    def _vpns(self):
        """Hai tường lửa chạy HA cùng khai một đường hầm, cùng báo thì chỉ là một sự cố."""
        cut = defaultdict(list)
        for key, monitor in self.monitors.items():
            for name in self.data.vpns.get(key, {}):
                if (key, name) in self.data.cut:
                    cut[monitor.device.site_id, name].append(monitor.device)
        for (site, name), devices in sorted(cut.items()):
            devices.sort(
                key=lambda row: ((Kind.VPN, row.pk, site, name[:255]) not in self.open, row.name)
            )
            self._vpn(devices[0], name, ", ".join(row.name for row in devices))

    def _vpn(self, device, name, who):
        self._add(
            kind=Kind.VPN,
            level=Level.WARNING,
            title=f"{who}, đường VPN {name} bị ngắt"[:300],
            device=device,
            site=device.site,
            item=name[:255],
            since=VPN_SINCE,
        )

    def _ups(self, device, ups):
        def old(item):
            return self.open.get((Kind.UPS, device.pk, device.site_id, item))

        name = device.name if device.kind == device.Kind.UPS else f"UPS của {device.name}"
        power = old("power")
        if device.pk in self.data.on_battery or (power and ups.on_battery):
            left = ""
            if ups.minutes is not None:
                left = f", còn khoảng {khoang(ups.minutes * 60)}"
            self._add(
                kind=Kind.UPS,
                level=Level.CRITICAL,
                # Giữ số phút lúc phát hiện, để sau này xem lại vẫn đúng.
                title=power.title if power else f"Mất điện lưới, {name} đang chạy bằng pin{left}",
                device=device,
                site=device.site,
                item="power",
                since=UPS_SINCE,
            )
        limit = self.thresholds.default.ups_load
        load = old("load")
        now = ups.load if load else self.data.ups_load.get(device.pk)
        if now is not None and now > limit - (UPS_MARGIN if load else 0):
            self._add(
                kind=Kind.UPS,
                level=Level.WARNING,
                title=f"{name} tải trên {limit}%",
                device=device,
                site=device.site,
                item="load",
                since=timedelta(minutes=0 if load else 5),
            )

    def _dhcp(self, device, scope):
        warning, critical = self.thresholds.dhcp(device.pk)
        old = self.open.get((Kind.DHCP, device.pk, device.site_id, scope.key[:255]))
        if old:
            warning -= DISK_MARGIN
            if old.is_critical:
                critical -= DISK_MARGIN
        if scope.percent < warning:
            return
        # Tên dải có thể chứa địa chỉ mạng, tin này đi ra Zalo, Telegram.
        name = without_address(scope.name, "một dải DHCP")
        guess = ", ước tính" if scope.is_guess else ""
        self._add(
            kind=Kind.DHCP,
            level=Level.CRITICAL if scope.percent >= critical else Level.WARNING,
            title=f"{device.name}, {name} đã cấp {scope.shown}% địa chỉ{guess}",
            device=device,
            site=device.site,
            item=scope.key[:255],
        )

    # Active Directory

    def _ad(self):
        rows = {
            key: found for key, found in sorted(self.data.infra.ad.items()) if key in self.monitors
        }
        for key, found in rows.items():
            device = self.monitors[key].device
            if found.is_stale(self.now):
                self._add(
                    kind=Kind.AD,
                    level=Level.WARNING,
                    title=f"{device.name} ngừng kiểm tra Active Directory",
                    device=device,
                    site=device.site,
                    item="check",
                    since=infra.STALE,
                )
                # Số cũ, không kết luận gì từ đó.
                continue
            for partner in found.partners:
                self._sync(device, partner)
        self._locked({key: found for key, found in rows.items() if not found.is_stale(self.now)})

    def _sync(self, device, partner):
        level = partner.level(self.now)
        if not level:
            return
        self._add(
            kind=Kind.AD,
            level=Level.CRITICAL if level == "danger" else Level.WARNING,
            title=f"{device.name} không đồng bộ được Active Directory từ {partner.name}",
            device=device,
            site=device.site,
            item=f"sync:{partner.name}"[:255],
            since=self.now - partner.last if partner.last else timedelta(0),
        )

    def _locked(self, rows):
        """Khoá tài khoản được chép sang mọi DC, nên mỗi domain chỉ báo một lần, từ một DC."""
        limit = self.thresholds.default.ad_locked
        domains = defaultdict(list)
        for key, found in rows.items():
            domains[found.domain].append((key, found))
        for domain, found in domains.items():
            item = f"locked:{domain}"[:255]
            old = {key for kind, key, _, name in self.open if (kind, name) == (Kind.AD, item)}
            # Đang mở sự cố ở DC nào thì theo tiếp DC đó.
            key, most = max(found, key=lambda pair: (pair[0] in old, pair[1].locked))
            if most.locked < limit:
                continue
            device = self.monitors[key].device
            self._add(
                kind=Kind.AD,
                level=Level.WARNING,
                title=f"{device.name}, {most.locked} tài khoản Active Directory đang bị khoá",
                device=device,
                site=device.site,
                item=item,
            )

    def _reboot(self, device, seconds):
        since = timedelta(seconds=seconds)
        finding = Finding(
            kind=Kind.REBOOT,
            level=Level.WARNING,
            title=f"{device.name} khởi động lại ngoài giờ bảo trì",
            device=device,
            site=device.site,
            since=since,
        )
        # Xét theo lúc khởi động: tắt máy trong giờ bảo trì, lên lại sau đó vẫn là có kế hoạch.
        if finding.key in self.open or not Quiet(self.now - since).maintenance_of(finding):
            self.findings[finding.key] = finding

    def _hardware(self, device, parts):
        storage = []
        for (part, name), state in sorted(parts.items()):
            label = f"{PARTS.get(part, part)} {name}".strip()
            if not state:
                continue
            if part in STORAGE_PARTS and state >= BROKEN:
                storage.append(label)
                continue
            self._add(
                kind=Kind.PART,
                level=Level.WARNING,
                title=f"{device.name}, {label} {'báo lỗi' if state >= BROKEN else 'cần kiểm tra'}",
                device=device,
                site=device.site,
                item=f"{part}:{name}"[:255],
            )
        if storage:
            self._add(
                kind=Kind.STORAGE,
                level=Level.CRITICAL,
                title=f"{device.name} hỏng ổ cứng hoặc RAID suy giảm",
                device=device,
                site=device.site,
                parts=tuple(storage),
            )

    # Lưu lượng

    def _flows(self):
        """Mỗi địa điểm một sự cố: một máy tải nhiều làm mọi cổng trên đường đi cùng tăng."""
        times = self.thresholds.default.flow_times
        floor = self.thresholds.default.flow_floor * 1e6
        old = {site: key for key in self.open if key[0] == Kind.FLOW for site in [key[2]]}
        sites = defaultdict(list)
        for row in self.flows:
            monitor = self.monitors.get(row.device_id)
            if monitor and monitor.device.kind in flows.KINDS:
                sites[monitor.device.site_id].append(row)
        for site_id, rows in sites.items():
            part = flows.CALM if site_id in old else 1
            high = [row for row in rows if row.is_over(times * part, floor * part)]
            if not high:
                continue
            if site_id in old:
                incident = self.open[old[site_id]]
                self._add(
                    kind=Kind.FLOW,
                    level=incident.level,
                    title=incident.title,
                    device=incident.device,
                    site=incident.site,
                    item=incident.item,
                )
                continue
            devices = {row.device_id: self.monitors[row.device_id].device for row in high}
            ends = flows.other_ends(set(devices))
            high = flows.nearest(high, ends, {key: row.kind for key, row in devices.items()})
            first, device = high[0], devices[high[0].device_id]
            usual = bps(first.usual) if first.usual >= 1e6 else "gần như không có"
            self._add(
                kind=Kind.FLOW,
                level=Level.WARNING,
                title=f"{device.name}, cổng {first.port} lên {bps(first.bps)}, thường {usual}",
                device=device,
                site=device.site,
                item=first.port[:255],
                since=timedelta(minutes=flows.MINUTES),
                flows=tuple(
                    flows.describe(high, ends, {key: row.name for key, row in devices.items()})
                ),
            )

    # Cổng gần đầy, nhiều lỗi

    def _ports(self):
        """Mỗi thiết bị một sự cố cho mỗi loại, thêm cổng khác thì báo lại."""
        setup = self.thresholds.default
        limits = {
            "full": (setup.has_port_full, setup.port_full, "gần đầy băng thông"),
            "errors": (setup.has_port_errors, setup.port_errors / 60, "có nhiều gói lỗi"),
        }
        for item, (is_on, limit, words) in limits.items():
            for key, ports in self.data.ports[item].items() if is_on else ():
                monitor = self.monitors.get(key)
                if not monitor or monitor.device.kind not in flows.KINDS:
                    continue
                device = monitor.device
                old = self.open.get((Kind.PORT, key, device.site_id, item))
                bar = limit * PORT_CALM if old else limit
                high = sorted((name for name, value in ports.items() if value >= bar), key=natural)
                if not high:
                    continue
                more = f", {len(high) - 1} cổng khác" if len(high) > 1 else ""
                self._add(
                    kind=Kind.PORT,
                    level=Level.WARNING,
                    title=f"{device.name}, cổng {high[0]}{more} {words}",
                    device=device,
                    site=device.site,
                    item=item,
                    parts=tuple(high),
                    since=timedelta(minutes=0 if old else 10),
                )

    # Sự cố cũ không còn trong findings

    def is_over(self, incident):
        """True là đã hết, False là chưa đủ số liệu để kết luận nên vẫn để mở."""
        if incident.kind == Kind.ALL:
            return not self.all_silent
        key = incident.device_id
        if incident.kind == Kind.SITE:
            # Thiết bị nào trả lời đều cũng là đường mạng đã thông, kể cả khi cửa ngõ còn im lặng.
            return any(
                self.data.is_steady(monitor.device_id)
                for monitor in self.monitors.values()
                if monitor.device.site_id == incident.site_id
            )
        if incident.kind == Kind.LOST:
            return self.data.is_steady(key)
        if incident.kind in (Kind.CPU, Kind.RAM):
            return key in self.data.highest[incident.kind]
        if incident.kind == Kind.DISK:
            return key in self.data.disks
        if incident.kind == Kind.VPN:
            # Đường hầm đã xoá khỏi tường lửa thì cũng coi là hết.
            is_read = self.data.read.get(key, 0) > 0
            return is_read and self.data.vpns.get(key, {}).get(incident.item, 1) > 0
        if incident.kind == Kind.FLOW:
            is_read = any(row.device_id == key for row in self.flows)
            return is_read or not self.thresholds.default.has_flow
        if incident.kind == Kind.PORT:
            return self.data.read.get(key, 0) > 0
        if incident.kind == Kind.AD:
            # Tác vụ trên DC ngừng thì các sự cố khác chưa biết đã hết chưa.
            found = self.data.infra.ad.get(key)
            if found and found.is_stale(self.now):
                return False
        if incident.kind in (Kind.UNREAD, Kind.UPS, Kind.DHCP, Kind.AD):
            # UPS đã rút dây, dải DHCP đã xoá thì cũng coi là hết.
            return self.data.read.get(key, 0) > 0
        if incident.kind == Kind.REBOOT:
            return self.now - incident.started_at >= timedelta(seconds=JUST_BOOTED)
        return key in self.data.parts

    def is_dropped(self, incident):
        """Thiết bị không còn được giám sát, đã chuyển địa điểm hoặc đã tắt báo."""
        if incident.kind == Kind.ALL:
            return False
        monitor = self.monitors.get(incident.device_id)
        if not monitor or monitor.device.site_id != incident.site_id:
            return True
        if incident.kind in (Kind.SITE, Kind.LOST, Kind.UNREAD):
            if incident.kind == Kind.SITE and not monitor.is_gateway:
                return True
            return self.lost[monitor.device_id][0] is None
        return False
