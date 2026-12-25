"""Đọc từ Prometheus mọi số liệu cần cho một lượt xét cảnh báo."""

from collections import defaultdict

from monitor import infra
from monitor.prometheus import query

PING = 'probe_success{job="ket-noi"}'
DATA = 'up{job=~"snmp|agent"}'
# Chu kỳ kiểm tra kết nối dài nhất, giây. Từng thiết bị xem monitor/pace.py.
EVERY = 30
CPU_WINDOW = "10m"
CPU_SAMPLES = 9
CPU_CALM = "5m"
UPTIME = "eve:uptime:seconds"
# Một hai lần đọc lỗi là chuyện thường, 10 phút thì cảnh báo ổ đĩa, phần cứng không còn đúng nữa.
UNREAD_AFTER = 600
# Chạy chưa tới mức này là vừa khởi động lại.
JUST_BOOTED = 3600
# Đường VPN ngắt lâu hơn mức này thì mới báo, đổi khoá định kỳ cũng làm ngắt vài giây.
VPN_DOWN = "2m"
# UPS tự thử pin vài giây, chập điện thoáng qua thì chưa báo.
UPS_BATTERY = "eve:ups:on_battery"
UPS_LOAD_WINDOW = "5m"
# Nhiều thiết bị đếm thời gian chạy bằng số 32 bit, quay về 0 sau 497 ngày dù không tắt.
COUNTER_LIMIT = 490 * 86400


def _by_device(expression):
    return {row.device_id: row.value for row in query(expression)}


def _by_item(expression, label):
    found = defaultdict(dict)
    for row in query(expression):
        found[row.device_id][row.labels[label]] = row.value
    return found


class Snapshot:
    def __init__(self, windows):
        """windows: các khoảng thời gian (giây) đang dùng để xét mất kết nối."""
        self._best, self._count = {}, {}
        for seconds in windows:
            self._best[seconds] = _by_device(
                f"max by (device) (max_over_time({PING}[{seconds}s])"
                f" or max_over_time({DATA}[{seconds}s]))"
            )
            self._count[seconds] = _by_device(
                f"max by (device) (count_over_time({PING}[{seconds}s]))"
            )
        # Có trả lời trong gần 1 phút qua hay không. Ngắn hơn 90 giây để lúc kết luận một
        # thiết bị mất kết nối thì đã biết các thiết bị khác cùng đường mạng ra sao.
        self.recent = _by_device(
            f"max by (device) (max_over_time({PING}[55s]) or max_over_time({DATA}[55s]))"
        )
        # Trả lời đều trong 1 phút. Thiết bị chập chờn chưa tính là đã hết sự cố.
        self.steady = _by_device(
            f"max by (device) (min_over_time({PING}[60s]) or min_over_time({DATA}[60s]))"
        )
        self.highest = {}
        self.lowest = {}
        for name in ("cpu", "ram"):
            metric = f"eve:{name}:percent"
            self.lowest[name] = _by_device(
                f"min_over_time({metric}[{CPU_WINDOW}])"
                f" and count_over_time({metric}[{CPU_WINDOW}]) >= {CPU_SAMPLES}"
            )
            self.highest[name] = _by_device(f"max_over_time({metric}[{CPU_CALM}])")
        self.disks = _by_item("eve:disk:percent", "disk")
        self.parts = defaultdict(dict)
        for row in query("eve:hardware:state"):
            name = (row.labels["part"], row.labels.get("name", ""))
            self.parts[row.device_id][name] = int(row.value)
        self.vpns = _by_item("eve:vpn:up", "name")
        self.cut = _cut()
        self.infra = infra.read()
        # Chạy bằng pin ở cả hai lần đọc gần nhất.
        self.on_battery = set(
            _by_device(
                f"min_over_time({UPS_BATTERY}[2m]) == 1 and count_over_time({UPS_BATTERY}[2m]) >= 2"
            )
        )
        self.ups_load = _by_device(f"min_over_time(eve:ups:load_percent[{UPS_LOAD_WINDOW}])")
        self.ports = {"full": _full_ports(), "errors": _bad_ports()}
        self.booted = _booted()
        self.unread = _unread()
        self.read = _by_device(f"max by (device) (max_over_time({DATA}[2m]))")

    def is_lost(self, device_id, seconds, every=EVERY):
        """Đủ số lần kiểm tra trong khoảng này mà không lần nào trả lời."""
        best = self._best[seconds].get(device_id)
        count = self._count[seconds].get(device_id, 0)
        return best == 0 and count >= seconds // every

    def answers(self, device_id):
        return self.recent.get(device_id, 0) > 0

    def is_steady(self, device_id):
        return self.steady.get(device_id, 0) > 0


def _full_ports():
    """{mã thiết bị: {cổng: phần trăm}}, tính chiều nhiều hơn, mức mà 8 phần 10 phút qua đều đạt."""
    way = "quantile_over_time(0.2, eve:port:{}_bps[10m]) / (eve:port:speed_bps > 0) * 100"
    return _by_item(
        f"max by (device, port) ({way.format('in')} or"
        f" label_replace({way.format('out')}, 'way', 'out', '', ''))",
        "port",
    )


def _bad_ports():
    """{mã thiết bị: {cổng: số gói lỗi mỗi giây}}, lỗi suốt 10 phút chứ không phải một đợt."""
    return _by_item("quantile_over_time(0.2, eve:port:errors_per_second[10m]) > 0", "port")


def _cut():
    """Các đường VPN đang ngắt mà trong 7 ngày qua có lúc nối: {(mã thiết bị, tên)}."""
    rows = query(
        f"max_over_time(eve:vpn:up[{VPN_DOWN}]) == 0 and max_over_time(eve:vpn:up[7d]) > 0"
    )
    return {(row.device_id, row.labels["name"]) for row in rows}


def _booted():
    """{mã thiết bị: số giây từ lúc khởi động lại}. Thiết bị mới thêm thì không tính."""
    young = _by_device(f"{UPTIME} < {JUST_BOOTED}")
    if not young:
        return {}
    chosen = "|".join(str(key) for key in young)
    before = _by_device(f'max_over_time({UPTIME}{{device=~"{chosen}"}}[7d])')
    return {
        key: seconds
        for key, seconds in young.items()
        if seconds + 60 < before.get(key, 0) < COUNTER_LIMIT
    }


def _unread():
    """Thiết bị vẫn trả lời ping mà 10 phút liền không đọc được số liệu qua SNMP, agent."""
    window = f"{UNREAD_AFTER // 60}m"

    def silent(job):
        up = f'up{{job="{job}"}}'
        # Đếm theo từng phút, không theo số lần đọc, vì mỗi thiết bị một chu kỳ đọc.
        known = f"count_over_time({up}[{window}:1m]) >= {UNREAD_AFTER // 60 - 1}"
        return f"(max_over_time({up}[{window}]) == 0 and {known})"

    # snmp_exporter vừa ngừng chạy thì lỗi không nằm ở thiết bị.
    collector = f'min_over_time(up{{job="he-thong", instance=~"snmp_exporter.*"}}[{window}]) == 1'
    # Vừa mất kết nối trong khoảng này thì chưa tính, chờ thiết bị chạy lại ổn định.
    reached = f"avg_over_time({PING}[{window}]) > 0.8"
    found = f"({silent('snmp')} and on() {collector} or {silent('agent')}) and on(device) {reached}"
    return set(_by_device(found))


def broken_collectors():
    """Các bộ thu số liệu không trả lời Prometheus trong 2 phút."""
    rows = query(
        'max_over_time(up{job="he-thong"}[2m]) == 0'
        ' and count_over_time(up{job="he-thong"}[2m]) >= 2'
    )
    return sorted(row.labels["instance"].partition(":")[0] for row in rows)
