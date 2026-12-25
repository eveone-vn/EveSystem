"""Tình trạng ghi trên từng ô của sơ đồ, lấy từ phần giám sát."""

from dataclasses import dataclass

from alerts.models import Incident, Level
from inventory.models import Device
from monitor.models import Monitor
from monitor.prometheus import PrometheusDown, query
from monitor.status import reachable


@dataclass(frozen=True)
class State:
    text: str
    level: str = ""


GOOD = State("Đang tốt", "ok")
LOST = State("Mất kết nối", "danger")
NO_DATA = State("Chưa có số liệu")
NOT_WATCHED = State("Chưa giám sát")
OFF = State("Đã ngừng dùng")


# Tên loại sự cố đứng một mình trên ô thì chưa nói rõ là đang hỏng.
SHORT = {
    Incident.Kind.PART: "Lỗi phần cứng",
    Incident.Kind.STORAGE: "Lỗi ổ cứng, RAID",
    Incident.Kind.REBOOT: "Vừa khởi động lại",
}


GROUPS = {
    "tot": "Đang tốt",
    "can-xem": "Cần xem",
    "mat": "Mất kết nối",
    "chua": "Chưa có số liệu",
}


class Health:
    """Đọc một lần cho cả sơ đồ."""

    def __init__(self):
        self.is_down = False
        self.watched = set(Monitor.objects.running().values_list("device_id", flat=True))
        self.incidents = {}
        for row in Incident.objects.open().order_by("started_at"):
            old = self.incidents.get(row.device_id)
            if old is None or (row.level == Level.CRITICAL and old.level != Level.CRITICAL):
                self.incidents[row.device_id] = row
        try:
            self.online = reachable() if self.watched else {}
        except PrometheusDown:
            self.online = {}
            self.is_down = True

    def of(self, device: Device):
        if not device.is_active:
            return OFF
        if device.pk not in self.watched:
            return NOT_WATCHED
        if self.online.get(device.pk) is False:
            return LOST
        if row := self.incidents.get(device.pk):
            level = "danger" if row.level == Level.CRITICAL else "warning"
            return State(SHORT.get(row.kind, row.get_kind_display()), level)
        return GOOD if self.online.get(device.pk) else NO_DATA

    def split(self, devices):
        """Chia thiết bị vào 4 nhóm tình trạng, dùng để lọc danh sách."""
        groups = {key: [] for key in GROUPS}
        for device in devices:
            state = self.of(device)
            if state is LOST:
                key = "mat"
            elif not state.level:
                key = "chua"
            else:
                key = "tot" if state is GOOD else "can-xem"
            groups[key].append(device.pk)
        return groups

    @staticmethod
    def values(metric):
        """{mã thiết bị: giá trị} của một số liệu tính trên cả máy."""
        try:
            return {row.device_id: row.value for row in query(metric)}
        except PrometheusDown:
            return {}

    @staticmethod
    def vpns():
        """{(mã thiết bị, tên đường VPN): đang nối}."""
        try:
            rows = query("eve:vpn:up")
        except PrometheusDown:
            return {}
        return {(row.device_id, row.labels["name"].lower()): row.value > 0 for row in rows}
