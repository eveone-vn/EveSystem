"""Khai báo thiết bị giả lập. Chạy bằng manage.py shell, địa chỉ nằm trong biến DIA_CHI."""

import os
from pathlib import Path

from inventory.models import Device, Site
from monitor import agent
from monitor.models import Monitor, SnmpAccount

site, _ = Site.objects.get_or_create(name="Trụ sở")
account = SnmpAccount(name="SNMP-GIA-LAP", version="2")
account.set_secret("community", "gia-lap")
account.save()
for pair in os.environ["DIA_CHI"].split():
    name, address = pair.split("=")
    device = Device.objects.create(name=f"GIA-{name}", kind="server", site=site, mgmt_ip=address)
    # Tên có đuôi là dòng máy khác của cùng một hãng, ví dụ aruba-ap, aruba-cx.
    profile = name.split("-")[0]
    if name.endswith("-agent"):
        Monitor.objects.create(device=device, profile=profile, method="agent")
        folder = Path("/tmp", name)  # noqa: S108 (chỉ có trong container web)
        folder.mkdir()
        (folder / "bo-cai").write_bytes(agent.package(device, profile, "127.0.0.1"))
    else:
        Monitor.objects.create(device=device, profile=profile, method="snmp2", account=account)
