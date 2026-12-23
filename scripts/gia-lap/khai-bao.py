"""Khai báo thiết bị giả lập. Chạy bằng manage.py shell, địa chỉ nằm trong biến DIA_CHI."""

import os
import sys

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
    if name == "agent":
        Monitor.objects.create(device=device, profile="windows", method="agent")
        sys.stdout.buffer.write(agent.windows_package(device, "127.0.0.1"))
    else:
        Monitor.objects.create(device=device, profile=name, method="snmp2", account=account)
