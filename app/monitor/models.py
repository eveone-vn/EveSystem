from django.db import models

from audit.tracking import audited
from inventory.models import Device


class MonitorQuerySet(models.QuerySet):
    def running(self):
        """Thiết bị đang được giám sát thật: đã bật, còn dùng, có IP để hỏi."""
        return self.filter(is_on=True, device__is_active=True, device__mgmt_ip__isnull=False)


@audited()
class Monitor(models.Model):
    """Khai báo giám sát của một thiết bị."""

    device = models.OneToOneField(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, related_name="monitor"
    )
    is_on = models.BooleanField("đang giám sát", default=True)

    objects = MonitorQuerySet.as_manager()

    class Meta:
        verbose_name = "giám sát"
        verbose_name_plural = "giám sát"

    def __str__(self):
        return self.device.name
