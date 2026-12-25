"""Chỗ đang lỗi của một sự cố: trang nào, dòng nào. Bấm vào cảnh báo là mở thẳng tới đó.

Phần sau #loi= cho biết dòng cần tô, trang đích có sẵn data-spot giống vậy (xem eve.js).
"""

from urllib.parse import quote, urlencode

from django.urls import reverse

from accounts.roles import allows
from backups.models import BackupJob
from directory.models import Controller
from inventory.models import Device
from logs.views import around

from .models import Kind


def at(url, *names):
    return f"{url}#loi={quote('|'.join(names), safe='')}"


def _map(site_id, device=None):
    query = {"dia-diem": site_id} | ({"thiet-bi": device.pk} if device else {})
    return f"{reverse('so-do')}?{urlencode(query)}"


def spot(incident, user):
    """(địa chỉ, chữ trên nút). Không xác định được chỗ lỗi thì là trang của sự cố."""
    kind, device = incident.kind, incident.device
    if kind == Kind.ALL:
        return reverse("so-do-dia-diem"), "Mở sơ đồ các địa điểm"
    if kind == Kind.SITE and incident.site_id:
        return _map(incident.site_id), "Mở sơ đồ địa điểm"
    if kind == Kind.BACKUP:
        number = incident.item.removeprefix("job-")
        if number.isdecimal() and BackupJob.objects.filter(pk=number).exists():
            return reverse("backup-job", args=[number]), "Mở job backup"
    if kind == Kind.LOGS and allows(user, "nk", 4):
        return reverse("nhat-ky-nguon"), "Xem nguồn gửi nhật ký"
    if not device:
        return incident.get_absolute_url(), "Mở sự cố"
    if kind == Kind.FLOW:
        return incident.get_absolute_url(), "Xem máy gây ra"
    page = device.get_absolute_url()
    if kind == Kind.LOST and device.is_active:
        # Máy ảo, module không có ô riêng trên sơ đồ mạng.
        if device.kind != Device.Kind.VM and not device.parent_id:
            return _map(device.site_id, device), "Mở đúng chỗ trên sơ đồ"
    if kind in (Kind.CPU, Kind.RAM):
        return at(page, kind), f"Mở biểu đồ {kind.upper()}"
    if kind == Kind.DISK:
        return at(page, "disk", incident.item), "Mở đúng ổ đĩa"
    if kind in (Kind.PART, Kind.STORAGE):
        names = [incident.item] if incident.item else []
        return at(page, "part", *names), "Mở phần cứng đang lỗi"
    if kind == Kind.VPN:
        return at(page, "vpn", incident.item), "Mở đúng đường VPN"
    if kind == Kind.UPS:
        return at(page, "ups"), "Mở bộ lưu điện"
    if kind == Kind.DHCP:
        return at(page, "dhcp", incident.item), "Mở đúng dải DHCP"
    if kind == Kind.AD:
        # Tên các tài khoản bị khoá chỉ xem được ở trang Active Directory.
        if incident.item.startswith("locked:") and allows(user, "at"):
            if Controller.objects.filter(device=device).exists():
                return reverse("ad", args=[device.pk]), "Xem tài khoản bị khoá"
        return at(page, "ad"), "Mở Active Directory"
    if kind == Kind.UNREAD and allows(user, "tb", 2):
        return reverse("giam-sat", args=[device.pk]), "Mở khai báo giám sát"
    if kind == Kind.PORT:
        return at(reverse("cong-switch-xem", args=[device.pk]), "port", *incident.parts), "Mở cổng"
    if kind in (Kind.REBOOT, Kind.ACCESS) and allows(user, "nk"):
        return around(device.pk, incident.started_at), "Mở nhật ký quanh lúc đó"
    return page, "Mở thiết bị"
