"""Nút sửa nhanh cho từng loại sự cố.

Mỗi nút chỉ mở một trang đã có của EveSystem. Việc đụng tới thiết bị vẫn phải xem trước, xác minh,
backup trước khi sửa như khi tự vào trang đó.
"""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.urls import reverse

from accounts.roles import can_open
from backups.models import BackupJob
from connect.models import DeviceAccount
from directory.models import Controller
from logs.views import around
from playbooks.models import Playbook

from .models import Kind
from .spots import at

Protocol = DeviceAccount.Protocol
# Trang mở từ một sự cố mang theo mã này để hiện dải hướng dẫn.
PARAM = "tu-su-co"


@dataclass(frozen=True)
class Fix:
    label: str
    icon: str
    url: str


def carry(url, incident):
    """Gắn mã sự cố vào địa chỉ, giữ nguyên phần #loi= phía sau."""
    page, mark, spot = url.partition("#")
    return f"{page}{'&' if '?' in page else '?'}{PARAM}={incident.pk}{mark}{spot}"


class _Buttons:
    def __init__(self, incident, device):
        self.incident, self.device, self.found = incident, device, []

    def add(self, label, icon, name, *args, **query):
        url = reverse(name, args=args) + (f"?{urlencode(query)}" if query else "")
        self.found.append(Fix(label, icon, url))

    def connect(self, web="Mở trang quản trị"):
        """SSH, Remote Desktop chỉ hiện khi đã khai tài khoản loại đó."""
        if not self.device or not self.device.is_active or not self.device.mgmt_ip:
            return
        protocols = set(self.device.accounts.values_list("protocol", flat=True))
        for protocol, icon in ((Protocol.SSH, "session"), (Protocol.RDP, "pc")):
            if protocol in protocols:
                self.add(f"Mở {protocol.label}", icon, "ssh-mo", self.device.pk, bang=protocol)
        self.add(web, "internet", "ssh-mo", self.device.pk, bang=Protocol.WEB)

    def config(self):
        """Lần đổi cấu hình gần đây, so với bản cũ, đưa về bản cũ."""
        self.add("Lần đổi cấu hình", "change", "nhat-ky-thay-doi", **{"thiet-bi": self.device.pk})
        if self.device.configs.exists():
            self.add("So cấu hình", "copy", "cau-hinh", self.device.pk)
            self.add("Đưa về bản cũ", "undo", "backup-tb", self.device.pk)

    def port(self):
        """Tới đúng cổng đang tăng, tắt cổng đó. Kịch bản tự từ chối cổng nối tới thiết bị mạng."""
        page = reverse("cong-switch-xem", args=[self.device.pk])
        self.found.append(
            Fix(f"Xem cổng {self.incident.item}", "switch", at(page, "port", self.incident.item))
        )
        if playbook := Playbook.objects.filter(starter="tat-cong", is_active=True).first():
            query = {"thiet-bi": self.device.pk, "o-cong": self.incident.item}
            self.add("Tắt cổng này", "stop", "chay-moi", playbook.pk, **query)

    def logs(self):
        url = around(self.device.pk, self.incident.started_at)
        self.found.append(Fix("Nhật ký lúc đó", "syslog", url))


WITH_LOGS = {
    *(Kind.LOST, Kind.SITE, Kind.REBOOT, Kind.PART, Kind.STORAGE, Kind.VPN, Kind.UPS),
    *(Kind.PORT, Kind.ACCESS, Kind.LOGS),
}


def fixes(incident, user):
    """Các nút theo thứ tự nên làm, chỉ gồm trang người này mở được."""
    kind, device = incident.kind, incident.device
    row = _Buttons(incident, device)
    if kind == Kind.BACKUP:
        _backup(row, incident.item.removeprefix("job-"))
    elif device:
        if kind == Kind.UNREAD:
            row.add("Khai báo, thử kết nối", "link", "giam-sat", device.pk)
        if kind == Kind.FLOW:
            row.port()
            row.logs()
        if kind == Kind.AD:
            if Controller.objects.filter(device=device).exists():
                row.add("Mở Active Directory", "shield", "ad", device.pk)
            else:
                row.add("Kết nối Active Directory", "shield", "ad-danh-sach")
        if kind == Kind.VPN:
            row.connect("Mở trang quản trị, nối lại VPN")
            row.add("Sơ đồ giữa các địa điểm", "topology", "so-do-dia-diem")
        else:
            row.connect()
        if kind in (Kind.CPU, Kind.RAM, Kind.VPN, Kind.UNREAD, Kind.ACCESS):
            row.config()
        if kind in WITH_LOGS:
            row.logs()
    return [
        Fix(fix.label, fix.icon, carry(fix.url, incident))
        for fix in row.found
        if can_open(user, fix.url)
    ]


def _backup(row, number):
    job = number.isdecimal() and BackupJob.objects.filter(pk=number).first()
    if not job:
        return
    row.device = job.source.device
    row.connect("Mở trang của NAS")
    row.add("Dung lượng còn lại", "storage", "thiet-bi-chi-tiet", row.device.pk)
