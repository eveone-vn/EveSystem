"""Ngưỡng đang áp dụng: ngưỡng riêng của thiết bị, không có thì lấy ngưỡng mặc định."""

from inventory.models import Device

from .models import AlertSettings, DeviceThreshold, Level

Metric = DeviceThreshold.Metric

MAIN_KINDS = {
    Device.Kind.FIREWALL,
    Device.Kind.ROUTER,
    Device.Kind.SWITCH,
    Device.Kind.SERVER,
    Device.Kind.STORAGE,
}
# Không bao giờ chạm tới, dùng khi thiết bị tắt báo một số liệu.
NEVER = 1000


def set_lost(device, seconds, reason):
    """Đặt riêng thời gian mất liên lạc của một thiết bị. None là dùng lại mức mặc định."""
    rows = DeviceThreshold.objects.filter(device=device, metric=Metric.LOST)
    row = rows.first()
    if seconds is None:
        if row:
            row.delete()
        return
    if row is None:
        row = DeviceThreshold(device=device, metric=Metric.LOST, reason=reason)
    elif not row.is_muted and row.seconds == seconds:
        return
    row.is_muted, row.seconds, row.reason = False, seconds, reason
    row.save()


class Thresholds:
    """Đọc một lần, dùng cho nhiều thiết bị."""

    def __init__(self):
        self.default = AlertSettings.load()
        self.own = {(row.device_id, row.metric): row for row in DeviceThreshold.objects.all()}

    def usual_lost(self, monitor):
        """(số giây, mức) mặc định, chưa tính ngưỡng riêng."""
        chosen = monitor.device.importance
        is_main = monitor.device.kind in MAIN_KINDS or monitor.is_gateway
        if chosen:
            is_main = chosen == Device.Importance.HIGH
        seconds = self.default.main_seconds if is_main else self.default.minor_minutes * 60
        return seconds, Level.CRITICAL if is_main else Level.WARNING

    def lost(self, monitor):
        """(số giây, mức). Số giây là None khi thiết bị này không báo mất kết nối."""
        seconds, level = self.usual_lost(monitor)
        own = self.own.get((monitor.device_id, Metric.LOST))
        if own:
            seconds = None if own.is_muted else own.seconds
        return seconds, level

    def percent(self, metric, device_id):
        """Ngưỡng của CPU, RAM."""
        own = self.own.get((device_id, metric))
        if own:
            return NEVER if own.is_muted else own.warning
        return getattr(self.default, metric)

    def _pair(self, metric, device_id, usual):
        """(ngưỡng Cảnh báo, ngưỡng Khẩn cấp)."""
        own = self.own.get((device_id, metric))
        if own:
            return (NEVER, NEVER) if own.is_muted else (own.warning, own.critical)
        return usual

    def disk(self, device_id):
        usual = self.default.disk_warning, self.default.disk_critical
        return self._pair(Metric.DISK, device_id, usual)

    def dhcp(self, device_id):
        usual = self.default.dhcp_warning, self.default.dhcp_critical
        return self._pair(Metric.DHCP, device_id, usual)
