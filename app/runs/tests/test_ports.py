from django.utils import timezone

from diagram.models import Link, Neighbour
from playbooks import starter
from playbooks.rules import Platform
from runs import plan, ports
from runs.device import Reply

from .base import RunTestCase


class PortTests(RunTestCase):
    def cut(self, code, platform, **values):
        values = {"cong": "GigabitEthernet1/0/5", "vlan": "30", "vlan_cu": "10"} | values
        return ports.refusal(self.fw, plan.lines(starter.STARTERS[code], platform, values))

    def test_ports_in_commands(self):
        for command, expected in (
            ("/interface disable ether5", ["ether5"]),
            ("/interface enable ether5", []),
            ("configure terminal\ninterface Gi1/0/5\nshutdown\nend", ["Gi1/0/5"]),
            ("configure terminal\ninterface Gi1/0/5\nno shutdown\nend", []),
            ("configure terminal\ninterface Gi1/0/5\nswitchport access vlan 3\nend", ["Gi1/0/5"]),
            ("configure terminal\ninterface 1/1/5\nvlan access 3\nend", ["1/1/5"]),
            ("configure terminal\ninterface 1/1/5\ndescription shutdown\nend", []),
            ('config system interface\nedit "port5"\nset status down\nnext\nend', ["port5"]),
        ):
            self.assertEqual(ports.cut_ports(command), expected, command)

    def test_uplink_from_the_diagram(self):
        switch = self.add_device("SW-01", kind="switch", mgmt_ip="10.0.0.9")
        server = self.add_device("SRV-01", kind="server", mgmt_ip="10.0.0.10")
        Link.objects.create(a=switch, a_port="1", b=self.fw, b_port="Gi1/0/5")
        Link.objects.create(a=self.fw, a_port="Gi1/0/6", b=server)
        for code in ("tat-cong", "gan-vlan"):
            self.assertIn("đang nối tới SW-01", self.cut(code, Platform.CISCO))
        self.assertEqual(self.cut("bat-cong", Platform.CISCO), "")
        self.assertEqual(self.cut("tat-cong", Platform.CISCO, cong="GigabitEthernet1/0/6"), "")

    def test_uplink_from_lldp_until_dismissed(self):
        row = Neighbour.objects.create(
            device=self.fw, port="ether5", name="SW-LA", seen_at=timezone.now()
        )
        self.assertIn("với SW-LA", self.cut("tat-cong", Platform.MIKROTIK, cong="ether5"))
        Neighbour.objects.filter(pk=row.pk).update(is_ignored=True)
        self.assertEqual(self.cut("tat-cong", Platform.MIKROTIK, cong="ether5"), "")

    def test_the_runner_refuses_too(self):
        """Cổng thành uplink sau lúc duyệt thì bộ chạy lệnh vẫn chặn."""
        version = self.save(starter.PORT_OFF)
        run = self.ask(version=version, values={"cong": "ether5"})
        switch = self.add_device("SW-01", kind="switch", mgmt_ip="10.0.0.9")
        Link.objects.create(a=self.fw, a_port="ether5", b=switch)
        state, note = self.tick(run)
        self.assertEqual(state, "failed")
        self.assertIn("đang nối tới SW-01", note)
        self.assertEqual(self.box.commands, [])


class ReplyTests(RunTestCase):
    def test_whole_words(self):
        def fits(text, value, expect="has", is_ok=True):
            return Reply(text, is_ok).fits({"value": value, "expect": expect})

        self.assertTrue(fits("ACTIVE", "active"))
        self.assertFalse(fits("inactive", "active"))
        self.assertTrue(fits("Access VLAN: 1\n", "Access VLAN: 1"))
        self.assertFalse(fits("Access VLAN: 10\n", "Access VLAN: 1"))
        # Tìm chữ không được có thì khớp cả một phần của từ, thà báo lỗi nhầm.
        self.assertFalse(fits("2 errors", "error", "has-not"))
        self.assertFalse(fits("", "error", "has-not", is_ok=False))
