"""So IP đã ghi với bảng ARP. Chỉ đưa khuyến nghị, không tự thêm, không tự xoá IP nào."""

from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import ArpSeen, IpAddress

QUIET = timedelta(days=30)
# Máy lạ chỉ ghé qua một lần từ lâu thì không nhắc nữa.
RECENT = timedelta(days=7)
KEEP = timedelta(days=365)


@transaction.atomic
def save_seen(source, found, now=None):
    """found: {ip: mac} vừa đọc từ thiết bị source."""
    now = now or timezone.now()
    known = {
        row.address: row for row in ArpSeen.objects.select_for_update().filter(site=source.site_id)
    }
    fresh, changed = [], []
    for address, mac in found.items():
        row = known.get(address)
        if row is None:
            seen = ArpSeen(site_id=source.site_id, address=address, mac=mac, source=source)
            seen.first_seen = seen.last_seen = now
            fresh.append(seen)
            continue
        if row.mac != mac:
            row.old_mac, row.mac, row.mac_changed_at = row.mac, mac, now
        row.last_seen, row.source = now, source
        changed.append(row)
    ArpSeen.objects.bulk_create(fresh, ignore_conflicts=True)
    fields = ["old_mac", "mac", "mac_changed_at", "last_seen", "source"]
    ArpSeen.objects.bulk_update(changed, fields, batch_size=500)
    ArpSeen.objects.filter(site=source.site_id, last_seen__lt=now - KEEP).delete()


@dataclass(frozen=True)
class Advice:
    kind: str  # la, vang, doi-mac
    address: str
    title: str
    detail: str
    subnet: object
    seen: object = None
    row: object = None


ORDER = {"la": 0, "doi-mac": 1, "vang": 2}


def advice(site, subnets, now=None):
    """Khuyến nghị cho một địa điểm. subnets: các dải đã khai báo ở địa điểm đó."""
    now, found = now or timezone.now(), []
    seen = {row.address: row for row in ArpSeen.objects.filter(site=site).select_related("source")}
    if not seen:
        return []
    for subnet in subnets:
        if subnet.network.version != 4:
            continue
        rows = {row.address: row for row in subnet.addresses.select_related("device")}
        here = {address: row for address, row in seen.items() if subnet.usable(address)}
        for address, row in here.items():
            if subnet.in_dhcp(address):
                continue  # máy trong dải DHCP đổi liên tục là bình thường
            if (
                address not in rows
                and address != subnet.gateway
                and not row.is_ignored
                and now - row.last_seen <= RECENT
            ):
                detail = f"MAC {row.mac}, {row.source.name} thấy từ {_day(row.first_seen)}"
                found.append(
                    Advice("la", address, "IP lạ, chưa khai báo", detail, subnet, seen=row)
                )
            elif row.mac_changed_at:
                detail = f"Từ {row.old_mac} thành {row.mac}, ngày {_day(row.mac_changed_at)}"
                found.append(
                    Advice(
                        "doi-mac",
                        address,
                        "Đổi địa chỉ MAC",
                        detail,
                        subnet,
                        seen=row,
                        row=rows.get(address),
                    )
                )
        found += _unused(subnet, rows, here, now)
    return sorted(found, key=lambda a: (ORDER[a.kind], tuple(map(int, a.address.split(".")))))


def covers(site, subnets, now=None):
    """Mấy ngày qua bảng ARP có IP nào thuộc các dải này không. Không có thì chưa kết luận được."""
    since = (now or timezone.now()) - RECENT
    seen = ArpSeen.objects.filter(site=site, last_seen__gte=since).values_list("address", flat=True)
    watched = [subnet for subnet in subnets if subnet.network.version == 4]
    return any(subnet.usable(address) for address in seen for subnet in watched)


def _unused(subnet, rows, here, now):
    """Chỉ xét khi đã theo dõi dải này đủ 30 ngày, đang còn đọc được bảng ARP của dải."""
    if not here:
        return
    since = min(row.first_seen for row in here.values())
    if now - since < QUIET or now - max(row.last_seen for row in here.values()) > RECENT:
        return
    for address, row in rows.items():
        if row.state != IpAddress.State.USED or address == subnet.gateway:
            continue
        seen = here.get(address)
        last = seen.last_seen if seen else max(row.created_at, since)
        if now - last < QUIET:
            continue
        days = (now - last).days
        text = f"Không thấy dùng {days} ngày"
        detail = f"Lần cuối {_day(last)}" if seen else "Chưa thấy lần nào từ khi theo dõi"
        owner = row.owner
        yield Advice(
            "vang", address, text, f"{owner}. {detail}" if owner else detail, subnet, row=row
        )


def _day(moment):
    return f"{timezone.localtime(moment):%d/%m/%Y}"
