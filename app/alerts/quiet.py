"""Khi nào thì chưa gửi tin: đang bảo trì, hoặc mức Cảnh báo xảy ra ngoài giờ làm việc."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.utils import timezone

from delivery.models import DeliverySettings

from .models import Kind, Maintenance


@dataclass(frozen=True)
class Hold:
    text: str
    until: datetime
    maintenance: Maintenance | None = None


class WorkHours:
    def __init__(self, setup):
        self.start, self.end, self.days = setup.work_from, setup.work_to, setup.work_days

    def _opening(self, day):
        return timezone.make_aware(datetime.combine(day, self.start))

    def opened_at(self, now):
        """Giờ mở cửa hôm nay nếu đang trong giờ làm việc."""
        local = timezone.localtime(now)
        if local.isoweekday() <= self.days and self.start <= local.time() < self.end:
            return self._opening(local.date())
        return None

    def next_opening(self, now):
        day = timezone.localtime(now).date()
        while day.isoweekday() > self.days or self._opening(day) <= now:
            day += timedelta(days=1)
        return self._opening(day)


class Quiet:
    def __init__(self, now):
        self.now = now
        self.setup = DeliverySettings.load()
        self.hours = WorkHours(self.setup)
        self.maintenances = list(Maintenance.objects.filter(starts_at__lte=now, ends_at__gt=now))

    def maintenance_of(self, incident):
        for row in self.maintenances:
            by_site = row.site_id and row.site_id == incident.site_id
            by_device = row.device_id and row.device_id == incident.device_id
            if incident.kind not in (Kind.ALL, Kind.NO_DATA) and (by_site or by_device):
                return row
        return None

    def hold(self, incident):
        if row := self.maintenance_of(incident):
            end = timezone.localtime(row.ends_at)
            text = f"đang bảo trì tới {end:%H:%M ngày %d/%m}, {row.reason}"
            return Hold(text, row.ends_at, row)
        if not incident.is_critical and not self.hours.opened_at(self.now):
            until = self.hours.next_opening(self.now)
            local = timezone.localtime(until)
            return Hold(f"ngoài giờ làm việc, để tới {local:%H:%M ngày %d/%m}", until)
        return None


def unclaimed(incidents):
    """Các sự cố phải hiện thành bảng: chưa ai nhận, không nằm trong giờ bảo trì."""
    quiet = Quiet(timezone.now())
    return [row for row in incidents if not row.acked_at and not quiet.maintenance_of(row)]
