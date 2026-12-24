"""Phạm vi được quét. Nơi duy nhất quyết định một IP có được quét hay không.

Web gọi lúc lên lịch, bộ quét gọi lại ngay trước khi gửi gói tin. Không chắc thì từ chối.
"""

import ipaddress
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.utils import timezone

from .models import ScanExclusion, ScanRange, ScanSettings

# Chỉ dải riêng của RFC 1918. Dải nhà mạng 100.64.0.0/10, link-local, multicast không nằm ở đây.
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
# Một dải lớn nhất 4.096 địa chỉ, để gõ nhầm /8 không thành quét cả mạng.
WIDEST = 20


class BadNetwork(ValueError):
    """Dải mạng không khai báo được, nội dung là câu giải thích cho người dùng."""


def parse(text, widest=WIDEST):
    try:
        network = ipaddress.ip_network(text.strip())
    except ValueError:
        raise BadNetwork("Chưa đúng dạng. Ví dụ: 10.10.0.0/24") from None
    if network.version != 4:
        raise BadNetwork("Chỉ quét dải IPv4")
    if not is_private(network):
        raise BadNetwork("Chỉ nhận dải mạng nội bộ: 10.x, 172.16 tới 172.31, 192.168.x")
    if network.prefixlen < widest:
        raise BadNetwork(f"Dải quá lớn, tối đa /{widest}. Chia thành nhiều dải nhỏ")
    return network


def is_private(network):
    return network.version == 4 and any(network.subnet_of(private) for private in PRIVATE)


def consent_problem(row, today):
    """Vì sao dải này chưa có căn cứ để quét, rỗng nghĩa là đủ."""
    if not row.is_active:
        return "Đang tạm dừng"
    if row.consent is None or row.consent.deleted_at:
        return "Chưa có văn bản đồng ý"
    if not row.signed_by or not row.valid_until:
        return "Thiếu người ký hoặc thời hạn của văn bản"
    if row.valid_until < today:
        return "Văn bản đồng ý đã hết hạn"
    return ""


@dataclass
class Scope:
    """Ảnh chụp phạm vi tại một thời điểm."""

    settings: ScanSettings
    ranges: list = field(default_factory=list)
    exclusions: list = field(default_factory=list)

    @classmethod
    def load(cls):
        return cls(
            ScanSettings.load(),
            list(ScanRange.objects.select_related("consent", "site")),
            [ipaddress.ip_network(row.network) for row in ScanExclusion.objects.all()],
        )

    def edges(self):
        """Địa chỉ mạng, broadcast của các dải: không phải máy nào, gửi tới là gửi cho cả mạng."""
        networks = [ipaddress.ip_network(row.network) for row in self.ranges]
        return {
            ipaddress.ip_network(address)
            for network in networks
            if network.num_addresses > 2
            for address in (network.network_address, network.broadcast_address)
        }

    def refusal(self, address, now=None):
        """Vì sao không được quét địa chỉ này lúc này. Chuỗi rỗng là được quét."""
        if not self.settings.is_on:
            return "Bộ quét đang tắt"
        now = timezone.localtime(now)
        if problem := self.outside(address, now.date()):
            return problem
        return "" if self.is_open(now) else "Ngoài khung giờ được quét"

    def outside(self, address, today):
        """Vì sao địa chỉ này nằm ngoài phạm vi, chưa xét tới giờ quét."""
        try:
            host = ipaddress.ip_network(ipaddress.ip_address(address))
        except ValueError:
            return "Không phải địa chỉ IP"
        if not is_private(host):
            return "Không phải IP nội bộ"
        if any(host.subnet_of(blocked) for blocked in self.exclusions):
            return "Nằm trong danh sách loại trừ"
        inside = [r for r in self.ranges if host.subnet_of(ipaddress.ip_network(r.network))]
        if not inside:
            return "Nằm ngoài các dải đã khai báo"
        if host in self.edges():
            return "Địa chỉ mạng hoặc broadcast"
        problems = [consent_problem(row, today) for row in inside]
        return problems[0] if all(problems) else ""

    def is_open(self, now):
        """Đang trong khung giờ không. Khung qua nửa đêm tính theo ngày bắt đầu."""
        setup, now = self.settings, timezone.localtime(now)
        if not setup.days or setup.start is None or setup.end is None:
            return False
        clock, day = now.time(), now.weekday()
        if setup.start < setup.end:
            return day in setup.days and setup.start <= clock < setup.end
        if clock >= setup.start:
            return day in setup.days
        return clock < setup.end and (day - 1) % 7 in setup.days

    def next_open(self, now=None):
        """Lần mở cửa gần nhất tính từ now, None nếu chưa khai báo khung giờ."""
        now = timezone.localtime(now)
        if self.is_open(now):
            return now
        setup = self.settings
        if not setup.days or setup.start is None or setup.end is None:
            return None
        for ahead in range(8):
            day = now.date() + timedelta(days=ahead)
            begin = timezone.make_aware(datetime.combine(day, setup.start))
            if day.weekday() in setup.days and begin > now:
                return begin
        return None

    def targets(self, row):
        """Các dải con được quét của một dải, đã bỏ loại trừ, broadcast. Chưa đủ căn cứ thì rỗng."""
        if consent_problem(row, timezone.localdate()):
            return []
        left = [ipaddress.ip_network(row.network)]
        if not is_private(left[0]):
            return []
        for blocked in [*self.exclusions, *self.edges()]:
            pieces = []
            for network in left:
                if network.subnet_of(blocked):
                    continue
                if blocked.subnet_of(network):
                    pieces.extend(network.address_exclude(blocked))
                else:
                    pieces.append(network)
            left = pieces
        return sorted(ipaddress.collapse_addresses(left))
