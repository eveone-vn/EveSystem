"""Quy tắc về IP dùng chung cho trang IP, trang thiết bị, nhập Excel.

IP quản trị của thiết bị cũng là một IP đang dùng, nên tự có một dòng trong bảng địa chỉ. Nhờ vậy
PostgreSQL chặn được trùng IP cho cả hai nơi khai báo.
"""

import ipaddress

from django.db import transaction


def subnet_of(site_id, address):
    from .models import Subnet

    return Subnet.objects.filter(site=site_id, network__chua=str(address)).first()


def owner_of(site_id, address, device_id=None):
    """Ai đang dùng IP này trong dải đã khai báo ở địa điểm đó. Rỗng nếu còn trống."""
    from .models import IpAddress

    row = (
        IpAddress.objects.filter(subnet__site=site_id, address=address, device__isnull=False)
        .exclude(device=device_id)
        .select_related("device")
        .first()
    )
    return row.device.name if row else ""


def sync_device(device):
    """Đưa IP quản trị của thiết bị vào bảng địa chỉ, bỏ dòng của IP cũ."""
    from inventory.models import Device

    from .models import IpAddress

    freed = []
    with transaction.atomic():
        subnet = None
        if device.is_active and device.mgmt_ip:
            subnet = subnet_of(device.site_id, device.mgmt_ip)
        for old in IpAddress.objects.filter(device=device, is_mgmt=True):
            if subnet is None or (old.subnet_id, old.address) != (subnet.pk, device.mgmt_ip):
                old.delete()
                freed.append(old)
        if subnet and subnet.usable(device.mgmt_ip):
            _take(subnet, device)
        # Thiết bị khác từng khai trùng IP vừa nhả ra thì nay được nhận.
        for old in freed:
            waiting = Device.objects.filter(
                site=old.subnet.site_id, is_active=True, mgmt_ip=old.address
            ).exclude(pk=device.pk)
            if other := waiting.first():
                _take(old.subnet, other)


def _take(subnet, device):
    from .models import IpAddress

    row = IpAddress.objects.filter(subnet=subnet, address=device.mgmt_ip).first()
    if row is None:
        row = IpAddress(subnet=subnet, address=device.mgmt_ip)
    elif row.device_id not in (None, device.pk) or row.is_mgmt:
        # Đã có thiết bị khác giữ IP này: không giành, trang IP nêu ra để xử lý.
        return
    row.device, row.is_mgmt, row.state = device, True, IpAddress.State.USED
    row.save()


def sync_subnet(subnet):
    """Dải mới hoặc vừa đổi: nhận các thiết bị đã khai báo IP quản trị nằm trong dải."""
    from inventory.models import Device

    for row in subnet.addresses.filter(is_mgmt=True):
        if ipaddress.ip_address(row.address) not in subnet.network:
            row.delete()
    for device in Device.objects.filter(site=subnet.site_id, is_active=True, mgmt_ip__isnull=False):
        if ipaddress.ip_address(device.mgmt_ip) in subnet.network:
            sync_device(device)


def clashes(site=None):
    """Thiết bị đang dùng có IP quản trị nằm trong dải nhưng IP đó đã thuộc về thiết bị khác."""
    from inventory.models import Device

    from .models import IpAddress, Subnet

    devices = Device.objects.filter(is_active=True, mgmt_ip__isnull=False)
    subnets = Subnet.objects.all()
    if site is not None:
        devices, subnets = devices.filter(site=site), subnets.filter(site=site)
    owners = {
        (row.subnet_id, row.address): row
        for row in IpAddress.objects.filter(device__isnull=False).select_related("device")
    }
    by_site = {}
    for subnet in subnets:
        by_site.setdefault(subnet.site_id, []).append(subnet)
    found = []
    for device in devices:
        address = ipaddress.ip_address(device.mgmt_ip)
        for subnet in by_site.get(device.site_id, ()):
            if address in subnet.network:
                row = owners.get((subnet.pk, device.mgmt_ip))
                if row and row.device_id != device.pk:
                    found.append({"device": device, "owner": row.device, "address": device.mgmt_ip})
    return found


def picture(subnet, rows, block=0):
    """Các ô để vẽ, mỗi lần tối đa 256 địa chỉ. rows: các dòng địa chỉ của dải."""
    by_address = {row.address: row for row in rows}
    first = int(subnet.network.network_address) + block * 256
    last = min(first + 256, int(subnet.network.broadcast_address) + 1)
    kind = ipaddress.IPv4Address if subnet.network.version == 4 else ipaddress.IPv6Address
    cells = []
    for number in range(first, last):
        address = str(kind(number))
        if not subnet.usable(address):
            continue
        row = by_address.get(address)
        if row:
            state = "giu" if row.state == row.State.RESERVED else "dung"
            text = row.owner or row.get_state_display()
        elif address == subnet.gateway:
            state, text = "dung", "Gateway"
        elif subnet.in_dhcp(address):
            state, text = "dhcp", "Dải cấp tự động của DHCP"
        else:
            state, text = "trong", "Còn trống"
        cells.append(
            {
                "address": address,
                "short": f".{address.rsplit('.', 1)[-1]}",
                "state": state,
                "text": text,
                "row": row,
            }
        )
    return cells


def next_free(subnet, taken):
    """IP trống đầu tiên, bỏ qua gateway, dải DHCP. taken: tập địa chỉ đã ghi."""
    if subnet.network.version == 6:
        return None
    for address in subnet.network.hosts():
        text = str(address)
        if text not in taken and text != subnet.gateway and not subnet.in_dhcp(text):
            return text
    return None


def usage(subnet, taken):
    """Đã dùng bao nhiêu. Dải DHCP tính là đã dùng vì không gán tay được nữa."""
    if not subnet.countable:
        return {"used": len(taken), "total": None, "free": None, "level": ""}
    used = {text for text in taken if not subnet.in_dhcp(text)}
    if subnet.gateway and not subnet.in_dhcp(subnet.gateway):
        used.add(subnet.gateway)
    count = len(used) + subnet.dhcp_size
    free = max(subnet.size - count, 0)
    level = "danger" if free == 0 else "warning" if free * 100 < subnet.size * 15 else ""
    return {
        "used": count,
        "total": subnet.size,
        "free": free,
        "level": level,
        "percent": round(count * 100 / subnet.size),
    }
