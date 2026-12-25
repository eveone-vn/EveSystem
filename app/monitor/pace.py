"""Chu kỳ đọc của từng thiết bị: bao lâu kiểm tra kết nối, bao lâu đọc số liệu, chờ bao lâu.

Prometheus nhận chu kỳ qua nhãn __scrape_interval__, __scrape_timeout__ trong danh sách thiết bị.
Số lần thử lại của SNMP không đặt được qua nhãn, nên mức Kiên nhẫn dùng module riêng trong snmp.yml.
"""

from diagram.models import Link
from inventory.models import Device

from .models import Monitor

Kind = Device.Kind
Pace, PingEvery = Monitor.Pace, Monitor.PingEvery
PATIENT = "kien_nhan_"
# (chu kỳ, thời gian chờ), giây. Dài hơn 90 giây thì cửa sổ 3 phút trong rules.yml không đủ hai lần
# đọc để tính lưu lượng, biểu đồ sẽ đứt đoạn.
RHYTHM = {Pace.FAST: (30, 25), Pace.NORMAL: (60, 30), Pace.PATIENT: (90, 85)}
# Mất các thiết bị này thì nhiều người bị ảnh hưởng.
ENTRY_KINDS = (Kind.FIREWALL, Kind.ROUTER)
IMPORTANT = (*ENTRY_KINDS, Kind.SERVER)


def labels(monitor):
    every, wait = RHYTHM[monitor.pace]
    return {"__scrape_interval__": f"{every}s", "__scrape_timeout__": f"{wait}s"}


def modules(monitor, names):
    return [PATIENT + name for name in names] if monitor.pace == Pace.PATIENT else names


def _core_switches():
    """Switch nối thẳng với tường lửa, router trên Sơ đồ."""
    links = Link.objects.values_list("a_id", "a__kind", "b_id", "b__kind")
    found = set()
    for a, a_kind, b, b_kind in links:
        if a_kind == Kind.SWITCH and b_kind in ENTRY_KINDS:
            found.add(a)
        if b_kind == Kind.SWITCH and a_kind in ENTRY_KINDS:
            found.add(b)
    return found


def ping_seconds(monitors):
    """{mã thiết bị: số giây giữa hai lần kiểm tra kết nối}."""
    cores, found = _core_switches(), {}
    for monitor in monitors:
        device = monitor.device
        is_important = monitor.is_gateway or device.kind in IMPORTANT or device.pk in cores
        auto = PingEvery.FAST if is_important else PingEvery.NORMAL
        found[device.pk] = int(monitor.ping_every or auto)
    return found
