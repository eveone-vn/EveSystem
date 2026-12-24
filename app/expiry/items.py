"""Gộp mục hết hạn với ngày bảo hành của thiết bị thành một danh sách.

Trang Hôm nay, trang Ngày hết hạn, báo cáo cùng lấy từ đây nên số liệu luôn khớp nhau.
"""

from dataclasses import dataclass
from datetime import date

from django.urls import reverse
from django.utils import timezone

from inventory.models import WARRANTY_SOON, Device, Site

from .models import Expiry

# Các mốc nhắc, tính theo số ngày còn lại.
MILESTONES = (WARRANTY_SOON.days, 30, 7)
WARRANTY = "warranty"
KINDS = [(WARRANTY, "Bảo hành"), *Expiry.Kind.choices]


@dataclass(frozen=True)
class Item:
    name: str
    kind: str
    site: Site | None
    day: date
    left: int
    edit_url: str
    renew_url: str
    active: bool = True
    # Mục tự đọc ngày từ chứng chỉ: (có trục trặc không, câu để hiện).
    auto: tuple = ()

    @property
    def kind_name(self):
        return dict(KINDS)[self.kind]

    @property
    def text(self):
        if self.left < 0:
            return f"Quá hạn {-self.left} ngày"
        return f"Còn {self.left} ngày" if self.left else "Hết hạn hôm nay"

    @property
    def level(self):
        """Màu của nhãn, đậm dần khi qua từng mốc nhắc."""
        far, near, urgent = MILESTONES
        if self.left <= urgent:
            return "chip-danger"
        if self.left <= near:
            return "chip-warning"
        return "chip-primary" if self.left <= far else ""


def _auto(row):
    if row.kind != Expiry.Kind.SSL or not row.ssl_address:
        return ()
    if row.check_problem:
        return True, f"Chưa đọc được chứng chỉ: {row.check_problem}"
    if not row.checked_at:
        return False, "Tự đọc từ chứng chỉ"
    return False, f"Tự đọc từ chứng chỉ, lúc {timezone.localtime(row.checked_at):%H:%M %d/%m}"


def _from_expiry(row, today):
    return Item(
        name=row.name,
        kind=row.kind,
        site=row.device.site if row.device else row.site,
        day=row.expires_on,
        left=(row.expires_on - today).days,
        edit_url=reverse("het-han-sua", args=[row.pk]),
        renew_url=reverse("het-han-gia-han", args=[row.pk]),
        active=row.is_active,
        auto=_auto(row),
    )


def _from_device(device, today):
    return Item(
        name=f"Bảo hành {device.name}",
        kind=WARRANTY,
        site=device.site,
        day=device.warranty_until,
        left=(device.warranty_until - today).days,
        edit_url=device.get_absolute_url(),
        renew_url=reverse("bao-hanh-gia-han", args=[device.pk]),
    )


def items(*, today=None, kind="", until=None, active=True):
    """Danh sách xếp theo ngày gần nhất. until: chỉ lấy tới ngày này."""
    today = today or timezone.localdate()
    found = []
    if kind != WARRANTY:
        rows = Expiry.objects.filter(is_active=active).select_related("device__site", "site")
        if kind:
            rows = rows.filter(kind=kind)
        if until:
            rows = rows.filter(expires_on__lte=until)
        found += [_from_expiry(row, today) for row in rows]
    if active and kind in ("", WARRANTY):
        devices = Device.objects.filter(is_active=True, warranty_until__isnull=False)
        if until:
            devices = devices.filter(warranty_until__lte=until)
        found += [_from_device(device, today) for device in devices.select_related("site")]
    return sorted(found, key=lambda item: (item.day, item.name))


def of_device(device):
    today = timezone.localdate()
    rows = device.expiries.filter(is_active=True).select_related("device__site")
    return [_from_expiry(row, today) for row in rows]


def for_home(found, limit):
    """Chọn mục hiện ở trang Hôm nay từ danh sách của due_soon.

    Mục đã quá hạn nằm riêng, nếu không thì vài thiết bị hết bảo hành từ lâu sẽ che mất
    chứng chỉ còn vài ngày. Mục còn không quá 7 ngày luôn hiện đủ, dù vượt giới hạn.
    """
    coming = [item for item in found if item.left >= 0]
    coming = [item for i, item in enumerate(coming) if i < limit or item.left <= MILESTONES[-1]]
    # Mới quá hạn đứng trước. Bảo hành đứng sau vì hết bảo hành thì hệ thống vẫn chạy.
    past = sorted(
        (item for item in found if item.left < 0),
        key=lambda item: (item.kind == WARRANTY, -item.left, item.name),
    )
    return coming, past[: limit // 2]


def due_soon(today=None):
    """Mục cần nhắc: đã quá hạn hoặc còn không quá 60 ngày."""
    today = today or timezone.localdate()
    return items(today=today, until=today + WARRANTY_SOON)
