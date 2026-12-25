from datetime import date

from diagram.models import InternetLine, Link, ServerRole, Zone
from inventory.models import Rack
from inventory.tests.test_devices import InventoryTestCase
from ipam.models import Subnet, Vlan
from monitor.models import Monitor
from monitor.tests.helpers import FakePrometheus

from .. import items as catalogue
from .. import score
from ..facts import Facts
from ..models import Need


class AssessTestCase(InventoryTestCase):
    """Trụ sở mẫu: một tường lửa sắp hết hỗ trợ, một core, hai switch tầng, một ESXi, một NAS."""

    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        rack = Rack.objects.create(site=self.hq, name="RACK-01")
        self.fw = self.add_device(vendor="Fortinet", model="FortiGate 60E", rack=rack)
        self.core = self.add_device("SW-CORE", kind="switch", vendor="Cisco", model="C1000-24T")
        self.one = self.add_device("SW-TANG1", kind="switch", vendor="Cisco", model="C1000-48P")
        self.two = self.add_device("SW-TANG2", kind="switch", vendor="Cisco", model="C1000-48P")
        self.esxi = self.add_device("ESXI-01", kind="server", rack=rack)
        self.nas = self.add_device("NAS-BACKUP", kind="storage")
        self.dc = self.add_device("SRV-DC01", kind="vm")
        self.erp = self.add_device("SRV-ERP", kind="vm")
        for device in (self.dc, self.erp):
            role = "Domain Controller" if device == self.dc else "ERP"
            ServerRole.objects.create(device=device, host=self.esxi, backup_to=self.nas, role=role)
        InternetLine.objects.create(device=self.fw, name="FPT", speed="400 Mbps")
        self.wire(self.fw, self.core)
        for device in (self.one, self.two, self.esxi, self.nas):
            self.wire(self.core, device)
        self.need = Need.objects.create(
            site=self.hq, people=85, wired=92, cameras=16, aps=8, internet=600, ram=142,
            storage="7.4", watts=1450,
        )  # fmt: skip

    def wire(self, a, b, **extra):
        return Link.objects.create(a=a, b=b, **extra)

    def watch(self, *devices, **extra):
        for device in devices:
            device.mgmt_ip = device.mgmt_ip or f"10.9.0.{device.pk % 250 + 1}"
            device.save()
            Monitor.objects.create(device=device, method="ping", **extra)

    def facts(self, site=None):
        return Facts(site or self.hq)

    def look(self, key, site=None):
        """Kết quả của một tiêu chí."""
        facts = self.facts(site)
        return next((row for row in score.look_all(facts) if row.key == key), None)

    def items(self):
        facts = self.facts()
        results = score.look_all(facts)
        return {item.key: item for item in catalogue.build(facts, results)}, results

    def subnet(self, network, name="", number=None, site=None):
        site = site or self.hq
        vlan = Vlan.objects.create(site=site, number=number, name=name) if number else None
        return Subnet.objects.create(site=site, network=network, name=name, vlan=vlan)

    def zone(self, name, trust, *vlans):
        zone = Zone.objects.create(site=self.hq, name=name, trust=trust)
        zone.vlans.set(vlans)
        return zone


FAR = date(2040, 1, 1)
