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


class Thresholds:
    """Đọc một lần, dùng cho nhiều thiết bị."""

    def __init__(self):
        self.default = AlertSettings.load()
        self.own = {(row.device_id, row.metric): row for row in DeviceThreshold.objects.all()}

    def lost(self, monitor):
        """(số giây, mức). Số giây là None khi thiết bị này không báo mất kết nối."""
        device = monitor.device
        is_main = device.kind in MAIN_KINDS or monitor.is_gateway
        seconds = self.default.main_seconds if is_main else self.default.minor_minutes * 60
        own = self.own.get((device.pk, Metric.LOST))
        if own:
            seconds = None if own.is_muted else own.seconds
        return seconds, Level.CRITICAL if is_main else Level.WARNING

    def percent(self, metric, device_id):
        """Ngưỡng của CPU, RAM."""
        own = self.own.get((device_id, metric))
        if own:
            return NEVER if own.is_muted else own.warning
        return getattr(self.default, metric)

    def disk(self, device_id):
        """(ngưỡng Cảnh báo, ngưỡng Khẩn cấp)."""
        own = self.own.get((device_id, Metric.DISK))
        if own:
            return (NEVER, NEVER) if own.is_muted else (own.warning, own.critical)
        return self.default.disk_warning, self.default.disk_critical
