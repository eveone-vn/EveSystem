"""Mô phỏng thời gian: thiết bị được kiểm tra mỗi 30 giây, bộ xét cảnh báo chạy mỗi 15 giây."""

from datetime import datetime, timedelta
from unittest import mock

from django.utils import timezone

from alerts.engine import Engine
from inventory.models import Device, Site
from monitor.infra import Infra
from monitor.models import Monitor
from monitor.prometheus import PrometheusDown

START = timezone.make_aware(datetime(2026, 12, 23, 9, 0))


class World:
    def __init__(self, test):
        self.second = 0
        self.engine = Engine()
        self.down = set()
        self.probes = {}
        self.disks, self.parts, self.booted = {}, {}, {}
        self.forecasts = {}
        # Cổng gần đầy (phần trăm), nhiều lỗi (gói mỗi giây): {mã thiết bị: {cổng: số}}.
        self.ports = {"full": {}, "errors": {}}
        # {mã thiết bị: {tên đường VPN: đang nối}}, đường ngắt đủ lâu nằm trong cut.
        self.vpns, self.cut = {}, set()
        # UPS, DHCP, Active Directory. on_battery, ups_load tính theo infra, coi như đã đủ lâu.
        self.infra = Infra()
        self.load = {"cpu": {}, "ram": {}}
        # Thiết bị còn kết nối mà không đọc được số liệu.
        self.unread = set()
        # Các cổng đã có mức thường: alerts.flows.Flow.
        self.flows = []
        self.broken = []
        self.is_prometheus_down = False
        self.sites = {}
        patch = mock.patch("alerts.flows.read", lambda now: self.flows)
        patch.start()
        test.addCleanup(patch.stop)
        patch = mock.patch("monitor.forecast.of_devices", lambda now: self.forecasts)
        patch.start()
        test.addCleanup(patch.stop)
        for name, new in (("Snapshot", self._snapshot), ("broken_collectors", None)):
            target = "alerts.rules" if new else "alerts.engine"
            patch = mock.patch(f"{target}.{name}", new or (lambda: self.broken))
            patch.start()
            test.addCleanup(patch.stop)

    @property
    def now(self):
        return START + timedelta(seconds=self.second)

    def device(self, name, place="Trụ sở", kind="switch", **fields):
        site = self.sites.get(place) or Site.objects.create(name=place)
        self.sites[place] = site
        device = Device.objects.create(name=name, kind=kind, site=site, mgmt_ip="10.0.0.1")
        Monitor.objects.create(device=device, **fields)
        self.probes[device.pk] = []
        return device

    def go_to(self, day, hour, minute=0):
        """Nhảy thẳng tới một giờ trong tháng 12/2026, không chạy khoảng giữa."""
        wanted = timezone.make_aware(datetime(2026, 12, day, hour, minute))
        self.second = int((wanted - START).total_seconds())
        self.probes = {key: [] for key in self.probes}

    def run(self, seconds):
        for _ in range(seconds // 5):
            self.second += 5
            for number, (key, seen) in enumerate(self.probes.items()):
                # Prometheus rải giờ kiểm tra để không hỏi mọi thiết bị cùng lúc.
                if (self.second + 5 * number) % 30 == 0:
                    seen.append((self.second, key not in self.down))
            if self.second % 15 == 0:
                self.engine.run(self.now)

    def _snapshot(self, windows):
        if self.is_prometheus_down:
            raise PrometheusDown("URLError")
        return FakeSnapshot(self)


class FakeSnapshot:
    def __init__(self, world):
        self.world = world
        self.disks, self.parts = world.disks, world.parts
        self.vpns, self.cut = world.vpns, world.cut
        self.infra, self.ports = world.infra, world.ports
        self.on_battery = {key for key, ups in world.infra.ups.items() if ups.on_battery}
        self.ups_load = {key: ups.load for key, ups in world.infra.ups.items() if ups.load}
        self.lowest = self.highest = world.load
        self.unread = world.unread
        self.read = {key: float(key not in world.unread | world.down) for key in world.probes}

    def _seen(self, device_id, seconds):
        start = self.world.second - seconds
        return [ok for at, ok in self.world.probes[device_id] if at > start]

    @property
    def booted(self):
        """world.booted: {mã thiết bị: giây thứ mấy thì khởi động}."""
        ages = {key: self.world.second - at for key, at in self.world.booted.items()}
        return {key: age for key, age in ages.items() if 0 <= age < 3600}

    def is_lost(self, device_id, seconds, every=30):
        # Thế giới giả lập chỉ kiểm tra 30 giây một lần, dù thiết bị đặt 10 giây.
        seen = self._seen(device_id, seconds)
        return len(seen) >= seconds // 30 and not any(seen)

    def answers(self, device_id):
        return any(self._seen(device_id, 55))

    def is_steady(self, device_id):
        seen = self._seen(device_id, 60)
        return bool(seen) and all(seen)
