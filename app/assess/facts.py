"""Gom dữ liệu EveSystem đang có về một địa điểm. Chỉ đọc, mỗi thứ đọc một lần."""

import ipaddress
import math
import re
from collections import defaultdict
from datetime import timedelta
from functools import cached_property

from django.db.models import Q
from django.utils import timezone

from backups.models import BackupJob
from configs.models import ConfigCopy, ConfigText
from diagram import checks, graphs
from diagram.models import BackupCopy, Link, OpenPolicy, Zone
from hardening.models import Check
from internet.models import NetSettings
from inventory.models import Device
from ipam.models import Subnet, Vlan
from logs import store
from monitor import ports
from monitor.models import Monitor
from monitor.prometheus import PrometheusDown, query
from work.models import Task

from .models import LifeEnd, Need, Rulebook, squeeze

TB = 1e12
# {mã: (mặc định, thấp nhất, cao nhất, tên)}. Quản trị viên sửa được ở trang Bộ tiêu chí.
FACTORS = {
    "tuong-lua": (1.5, 1, 5, "Thông lượng tường lửa so với tổng Internet, lần"),
    "poe-camera": (15.4, 4, 90, "Điện PoE cho một camera, W"),
    "poe-ap": (30, 7, 90, "Điện PoE cho một AP, W"),
    "moi-nguoi": (2, 1, 5, "Số thiết bị Wi-Fi mỗi người dùng"),
    "moi-ap": (30, 5, 100, "Số thiết bị mỗi AP phục vụ"),
    "o-dia": (80, 50, 95, "Ổ lưu trữ dùng tới mức này là sắp đầy, %"),
    "cpu": (80, 40, 95, "CPU dùng tới mức này là hết sức, %"),
    "nhiet": (70, 30, 90, "Nhiệt độ thiết bị cao nhất, °C"),
    "cong-suat": (0.9, 0.5, 1, "Hệ số công suất của UPS"),
    "tai-ups": (0.8, 0.4, 1, "Tải tối đa nên đặt lên UPS, phần của công suất"),
    "tai-o": (0.7, 0.4, 0.95, "Phần ổ lưu trữ mới được dùng tối đa"),
}


def up(value):
    """Làm tròn lên. 84,00000001 do máy tính nhân số lẻ vẫn là 84."""
    return math.ceil(round(value, 6))


Kind = Device.Kind


def guess_need(site):
    """Phiếu nhu cầu điền sẵn từ kiểm kê, chưa lưu. Số nào không suy ra được thì để trống."""
    counts = defaultdict(int)
    for kind in Device.objects.filter(site=site, is_active=True).values_list("kind", flat=True):
        counts[kind] += 1
    # Gói cước chỉ khai cho nơi đặt EveSystem, nên chỉ điền khi hệ thống có một địa điểm.
    is_only = not Device.objects.filter(is_active=True).exclude(site=site).exists()
    plan = NetSettings.load().plan_down if is_only else None
    return Need(site=site, cameras=counts[Kind.CAMERA], aps=counts[Kind.WIFI], internet=plan)


class Facts:
    def __init__(self, site, need=None, book=None, now=None):
        self.site = site
        self.need = need or Need.objects.filter(site=site).first() or guess_need(site)
        self.book = book or Rulebook.load()
        self.now = now or timezone.now()
        self.today = timezone.localdate(self.now)
        self.is_down = False

    # ---- Danh mục, sơ đồ

    @cached_property
    def net(self):
        return graphs.network(self.site)

    @cached_property
    def devices(self):
        """Mọi thiết bị đang dùng ở địa điểm, cả máy ảo. Module rời tính theo thiết bị chính."""
        return list(
            Device.objects.filter(site=self.site, is_active=True, parent=None)
            .select_related("site", "rack")
            .order_by("name")
        )

    def of(self, *kinds):
        return [device for device in self.devices if device.kind in kinds]

    @cached_property
    def by_pk(self):
        return {device.pk: device for device in self.devices}

    @cached_property
    def network_devices(self):
        return self.of(*Device.NETWORK)

    @cached_property
    def edge(self):
        """Tường lửa hoặc router đứng ở cửa ngõ."""
        gateway = self.net.gateway
        if gateway and gateway.kind in (Kind.FIREWALL, Kind.ROUTER):
            return gateway
        doors = self.of(Kind.FIREWALL) or self.of(Kind.ROUTER)
        return doors[0] if doors else None

    @cached_property
    def spare_edge(self):
        """Tường lửa cùng loại, cùng hãng với máy cửa ngõ, nhận việc thay được."""
        if self.edge is None:
            return None
        same = self.edge.vendor.strip().lower()
        for device in self.of(self.edge.kind):
            if device.pk != self.edge.pk and same and device.vendor.strip().lower() == same:
                return device
        return None

    @cached_property
    def wires(self):
        """{mã thiết bị: {mã thiết bị kia: số dây}} trong địa điểm, không tính VPN, dây AI gợi ý."""
        found = defaultdict(lambda: defaultdict(int))
        here = {device.pk for device in self.net.devices}
        for link in self.net.links:
            if link.kind == Link.Kind.VPN or link.source == Link.Source.AI:
                continue
            if link.a_id in here and link.b_id in here:
                found[link.a_id][link.b_id] += 1
                found[link.b_id][link.a_id] += 1
        return found

    @cached_property
    def weak(self):
        return checks.weak_points(self.net)

    @cached_property
    def core(self):
        """Switch nối với nhiều switch khác nhất, không có thì switch có nhiều dây nhất."""
        switches = self.of(Kind.SWITCH)
        others = {device.pk for device in switches}

        def rank(device):
            near = self.wires.get(device.pk, {})
            is_next = bool(self.edge) and self.edge.pk in near
            return sum(pk in others for pk in near), is_next, len(near)

        linked = [device for device in switches if self.wires.get(device.pk)]
        return max(linked, key=rank) if linked else None

    @cached_property
    def access(self):
        """Các switch còn lại, trừ core thứ hai (nối cửa ngõ, chung switch với core)."""
        rest = [device for device in self.of(Kind.SWITCH) if device != self.core]
        if self.core is None or self.edge is None:
            return rest
        switches = {device.pk for device in rest}
        near = self.wires.get(self.core.pk, {}).keys() & (switches | {self.core.pk})

        def is_twin(device):
            mine = self.wires.get(device.pk, {}).keys()
            return self.edge.pk in mine and bool(mine & near)

        return [device for device in rest if not is_twin(device)]

    # ---- Vùng, VLAN

    @cached_property
    def zones(self):
        return list(Zone.objects.filter(site=self.site).prefetch_related("vlans", "zonerules_out"))

    @cached_property
    def policies(self):
        rows = OpenPolicy.objects.filter(source__site=self.site)
        return list(rows.select_related("source", "target"))

    @cached_property
    def vlans(self):
        return list(Vlan.objects.filter(site=self.site))

    @cached_property
    def subnets(self):
        return list(Subnet.objects.filter(site=self.site).select_related("vlan"))

    @cached_property
    def subnet_of(self):
        """{mã thiết bị: dải IP chứa IP quản trị}."""
        found = {}
        for device in self.devices:
            if not device.mgmt_ip:
                continue
            address = ipaddress.ip_address(device.mgmt_ip)
            for subnet in self.subnets:
                if address in ipaddress.ip_network(str(subnet.network)):
                    found[device.pk] = subnet
                    break
        return found

    # ---- Máy chủ, backup

    @cached_property
    def plant(self):
        """(sơ đồ, máy chủ, kho backup, mọi máy, tình trạng)."""
        return graphs.servers(self.site)

    @property
    def hosts(self):
        """Máy chủ đang chạy máy ảo."""
        return [host for host in self.plant[1] if host.device and host.guests]

    @property
    def machines(self):
        return self.plant[3]

    @property
    def stores(self):
        return [store for store in self.plant[2] if store.protects or store.jobs]

    @cached_property
    def jobs(self):
        rows = BackupJob.objects.watched().filter(source__device__site=self.site)
        return list(rows.select_related("source__device"))

    @cached_property
    def far_copies(self):
        """Bản sao khai là nằm ngoài địa điểm, hoặc máy backup thẳng về NAS ở địa điểm khác."""
        boxes = {store.device.pk for store in self.stores}
        copies = list(BackupCopy.objects.filter(nas__in=boxes, is_offsite=True))
        away = [store.device for store in self.stores if store.device.site_id != self.site.pk]
        return [*copies, *away]

    # ---- Cấu hình

    @cached_property
    def config(self):
        """{mã thiết bị: các dòng cấu hình đã ẩn bí mật}."""
        rows = ConfigText.objects.filter(device__in=self.by_pk)
        return {row.device_id: [line.strip() for line in row.text.splitlines()] for row in rows}

    def says(self, device, *starts):
        """Cấu hình có dòng bắt đầu bằng một trong các chữ này. None là chưa có cấu hình."""
        lines = self.config.get(device.pk)
        if lines is None:
            return None
        return any(line.lower().startswith(starts) for line in lines)

    @cached_property
    def backed_up(self):
        """Mã thiết bị có bản cấu hình còn đúng trong 2 ngày qua."""
        rows = ConfigCopy.objects.filter(
            device__in=self.by_pk, last_seen__gte=self.now - timedelta(days=2)
        )
        return set(rows.values_list("device_id", flat=True))

    @cached_property
    def rules(self):
        """{mã thiết bị: {mã quy tắc: kết quả}} của lần kiểm tra cấu hình gần nhất."""
        rows = Check.objects.filter(device__in=self.by_pk)
        return {
            row.device_id: {key: found["state"] for key, found in row.results.items()}
            for row in rows
        }

    # ---- Giám sát

    @cached_property
    def monitors(self):
        rows = Monitor.objects.running().filter(device__in=self.by_pk).select_related("account")
        return {row.device_id: row for row in rows}

    def ask(self, expression):
        """Số liệu của thiết bị ở địa điểm này. Không hỏi được thì danh sách rỗng."""
        if not self.monitors:
            return []
        try:
            return [row for row in query(expression) if row.device_id in self.by_pk]
        except PrometheusDown:
            self.is_down = True
            return []

    @cached_property
    def busy(self):
        """{mã thiết bị: CPU mà 95% thời gian trong 30 ngày không vượt quá}."""
        rows = self.ask("quantile_over_time(0.95, eve:cpu:percent[30d:10m])")
        return {row.device_id: row.value for row in rows}

    @cached_property
    def disks(self):
        """[(thiết bị, ổ, phần trăm)] của máy chủ, máy ảo, NAS."""
        kinds = (Kind.SERVER, Kind.VM, Kind.STORAGE)
        rows = [
            (self.by_pk[row.device_id], row.labels["disk"], row.value)
            for row in self.ask("eve:disk:percent")
            if self.by_pk[row.device_id].kind in kinds
        ]
        return sorted(rows, key=lambda row: -row[2])

    @cached_property
    def hardware(self):
        return self.ask("eve:hardware:state")

    @cached_property
    def heat(self):
        return self.ask("eve:temperature:celsius")

    @cached_property
    def storage(self):
        """TB đang dùng: số khai ở phiếu nhu cầu, không khai thì cộng ổ của máy chủ vật lý."""
        if self.need.storage is not None:
            return float(self.need.storage)
        rows = [
            row
            for row in self.ask("eve:disk:used_bytes")
            if self.by_pk[row.device_id].kind == Kind.SERVER
        ]
        return sum(row.value for row in rows) / TB if rows else None

    @cached_property
    def boards(self):
        ids = {device.pk for device in self.of(Kind.SWITCH)} & self.monitors.keys()
        try:
            return ports.boards(ids) if ids else {}
        except PrometheusDown:
            self.is_down = True
            return {}

    @cached_property
    def sockets(self):
        """{mã switch: số cổng đồng cho người dùng}. Thiếu một switch là chưa đủ để kết luận."""
        found = {}
        for pk, board in self.boards.items():
            count = sum(not one.is_fiber for face in board.faces for one in face.sockets)
            if count:
                found[pk] = count
        return found

    @cached_property
    def senders(self):
        """Địa chỉ đã gửi nhật ký trong 24 giờ. None là không hỏi được kho nhật ký."""
        start, end = store.stamp(self.now - timedelta(days=1)), store.stamp(self.now)
        try:
            return set(store.sources(start, end))
        except (store.StoreDown, store.TooWide):
            return None

    # ---- Vòng đời

    @cached_property
    def life(self):
        """{mã thiết bị: dòng vòng đời khớp nhất}. Model dài hơn thì đúng hơn."""
        table = sorted(LifeEnd.objects.all(), key=lambda row: -len(row.model))
        table = [(squeeze(row.vendor), model_pattern(row.model), row) for row in table]
        found = {}
        for device in self.devices:
            text = f"{device.vendor} {device.model}"
            for maker, pattern, row in table:
                if maker in squeeze(text) and pattern.search(device.model):
                    found[device.pk] = row
                    break
        return found

    # ---- Việc đã làm

    @cached_property
    def restore_test(self):
        """Việc thử khôi phục xong gần nhất."""
        return (
            Task.objects.filter(Q(site=self.site) | Q(site=None) | Q(device__site=self.site))
            .kept()
            .filter(closed_at__isnull=False, title__icontains="thử")
            .filter(title__icontains="khôi phục")
            .order_by("-closed_at")
            .first()
        )

    @cached_property
    def statements(self):
        return {row.criterion: row for row in self.site.statements.select_related("user")}

    # ---- Cỡ cần có. Mọi con số đưa ra đều tính ở đây để công thức chỉ có một chỗ.

    def factor(self, name):
        return self.book.factors.get(name, FACTORS[name][0])

    @property
    def ports_needed(self):
        """None khi chưa biết số máy cắm dây."""
        need = self.need
        if need.wired is None:
            return None
        return up((need.wired + need.cameras + need.aps) * need.times)

    @property
    def aps_needed(self):
        need = self.need
        if need.people is None:
            return None
        each = self.factor("moi-nguoi")
        return max(1, up(need.people * each * need.times / self.factor("moi-ap")))


def model_pattern(name):
    """60F khớp FortiGate 60F, FG-60F, không khớp 160F, 60FX. 2960-X khớp cả WS-C2960X-24TS-L."""
    parts = re.findall(r"\d+|[a-z]+|\+", name.lower())
    before = r"(?<!\d)" if parts[0].isdigit() else r"(?<![a-z])"
    # 2960+24TC-L: sau dấu cộng là số cổng.
    after = "" if parts[-1] == "+" else r"(?![a-z0-9+])"
    return re.compile(before + r"[-_ ]*".join(map(re.escape, parts)) + after, re.IGNORECASE)
