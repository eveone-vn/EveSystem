from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from alerts import culprits, flows
from alerts.flows import Flow
from alerts.models import AlertSettings, Incident, Kind, Maintenance, NormalFlow
from diagram.models import Link
from inventory.models import Device
from logs import store
from monitor.tests.helpers import FakePrometheus
from playbooks.models import Playbook

from .test_engine import EngineTestCase
from .test_panel import AlertTestCase

M = 1e6


class FlowEngineTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.switch = self.world.device("SW-1")
        self.firewall = self.world.device("FW-1", kind="firewall")
        self.server = self.world.device("SRV-1", kind="server")

    def flow(self, device, port, mbps, usual=40, way="in"):
        self.world.flows = [
            row for row in self.world.flows if (row.device_id, row.port) != (device.pk, port)
        ]
        self.world.flows.append(Flow(device.pk, port, way, mbps * M, usual * M))

    def test_three_times_is_told_two_times_is_not(self):
        self.flow(self.switch, "Gi0/5", 80)
        self.world.run(60)
        self.assertEqual(self.titles(), [])
        self.flow(self.switch, "Gi0/5", 120)
        self.world.run(60)
        self.assertEqual(self.titles(), ["SW-1, cổng Gi0/5 lên 120 Mbps, thường 40 Mbps"])
        incident = Incident.objects.get()
        self.assertEqual((incident.kind, incident.level), ("flow", "warning"))
        self.assertEqual(incident.flows[0]["bps"], 120 * M)

    def test_quiet_port_needs_the_floor(self):
        self.flow(self.switch, "Gi0/5", 19, usual=0)
        self.world.run(60)
        self.assertEqual(self.titles(), [])
        self.flow(self.switch, "Gi0/5", 25, usual=0)
        self.world.run(60)
        self.assertEqual(self.titles(), ["SW-1, cổng Gi0/5 lên 25 Mbps, thường gần như không có"])

    def test_one_incident_for_the_whole_way_and_the_nearest_port_comes_first(self):
        Link.objects.create(a=self.firewall, a_port="lan1", b=self.switch, b_port="Gi0/24")
        self.flow(self.firewall, "wan1", 400)
        self.flow(self.firewall, "lan1", 400)
        self.flow(self.switch, "Gi0/24", 390)
        self.flow(self.switch, "Gi0/5", 380, usual=2)
        self.flow(self.server, "Ethernet0", 380, usual=2)
        self.world.run(60)
        incident = Incident.objects.get()
        self.assertEqual((incident.device, incident.item), (self.switch, "Gi0/5"))
        self.assertEqual(len(incident.flows), 4)
        self.assertEqual(incident.flows[-1]["to"], "FW-1")

    def test_ends_only_when_well_below_the_limit(self):
        self.flow(self.switch, "Gi0/5", 150)
        self.world.run(60)
        self.flow(self.switch, "Gi0/5", 90)
        self.world.run(60)
        self.assertEqual(len(self.titles()), 1)
        self.flow(self.switch, "Gi0/5", 70)
        self.world.run(60)
        self.assertEqual(self.titles(), [])
        ended = Incident.objects.get().events.get(kind="ended")
        self.assertIn("về mức thường", ended.text)

    def test_no_number_is_not_the_end(self):
        self.flow(self.switch, "Gi0/5", 150)
        self.world.run(60)
        self.world.flows = []
        self.world.run(60)
        self.assertEqual(len(self.titles()), 1)

    def test_switched_off_and_own_limit(self):
        AlertSettings.objects.create(pk=1, flow_times=5)
        self.flow(self.switch, "Gi0/5", 150)
        self.world.run(60)
        self.assertEqual(self.titles(), [])
        AlertSettings.objects.update(flow_times=3)
        self.world.run(60)
        self.assertEqual(len(self.titles()), 1)
        AlertSettings.objects.update(has_flow=False)
        self.world.run(60)
        self.assertEqual(self.titles(), [])

    def test_maintenance_keeps_it_quiet(self):
        now = self.world.now
        Maintenance.objects.create(
            device=self.switch,
            starts_at=now,
            ends_at=now + timedelta(hours=2),
            reason="chép dữ liệu",
        )
        self.flow(self.switch, "Gi0/5", 150)
        self.world.run(60)
        self.assertEqual(self.subjects(), [])


class ReadTests(AlertTestCase):
    def rows(self, port="Gi0/5", now=150, usual=40):
        labels = {"device": self.switch.pk, "port": port}
        return {
            "eve:port:usual_bps": [(labels | {"way": "in"}, usual * M)],
            "eve:port:in_bps[10m]": [(labels, now * M), (labels | {"port": "moi"}, now * M)],
        }

    def test_ports_still_learning_are_left_out(self):
        self.prometheus.rows = self.rows()
        (row,) = flows.read(timezone.now())
        self.assertEqual((row.port, row.way, row.times), ("Gi0/5", "in", 3.75))

    def test_accepted_level_lasts_until_it_is_learned(self):
        self.prometheus.rows = self.rows()
        self.client.post(f"/su-co/{self.flow_incident().pk}/binh-thuong")
        now = timezone.now()
        self.assertEqual(flows.read(now)[0].usual, 150 * M)
        self.assertEqual(flows.read(now + timedelta(days=9))[0].usual, 40 * M)

    def flow_incident(self):
        row = {"device": self.switch.pk, "name": "SW-KHO", "port": "Gi0/5", "way": "in"}
        row |= {"bps": 150 * M, "usual": 40 * M, "to": ""}
        gone = row | {"device": 999999, "name": "SW-CU"}
        return self.incident(
            self.switch, "SW-KHO, cổng Gi0/5", kind=Kind.FLOW, item="Gi0/5", flows=[row, gone]
        )

    def test_normal_button_is_for_super_admin(self):
        incident = self.flow_incident()
        self.user.is_superuser = False
        self.user.save()
        url = f"/su-co/{incident.pk}"
        page = self.client.get(url)
        self.assertContains(page, "Các cổng cùng tăng")
        self.assertNotContains(page, "Bình thường?")
        self.assertNotContains(page, "may-gay-ra")
        self.assertEqual(self.client.post(f"{url}/binh-thuong").status_code, 403)
        self.assertEqual(self.client.get(f"{url}/may-gay-ra").status_code, 403)
        self.assertFalse(NormalFlow.objects.exists())

    def test_other_kinds_have_no_such_page(self):
        for name in ("binh-thuong", "may-gay-ra"):
            url = f"/su-co/{self.lost.pk}/{name}"
            answer = self.client.post(url) if name == "binh-thuong" else self.client.get(url)
            self.assertEqual(answer.status_code, 404)

    def test_panel_says_which_port(self):
        self.lost.delete()
        self.flow_incident()
        page = self.client.get("/su-co/bang").content.decode()
        self.assertIn("Cổng Gi0/5 đang vào 150 Mbps, thường 40 Mbps", page)
        self.assertIn("Cùng tăng: SW-CU cổng Gi0/5", page)

    def test_switch_off_button_opens_the_right_port(self):
        from alerts.fixes import fixes

        incident = self.flow_incident()
        Playbook.objects.filter(starter="tat-cong").delete()
        self.assertNotIn("Tắt cổng này", [fix.label for fix in fixes(incident, self.user)])
        playbook = Playbook.objects.create(name="Tắt thử", starter="tat-cong")
        found = {fix.label: fix.url for fix in fixes(incident, self.user)}
        self.assertIn(f"/cong/chay/{playbook.pk}?", found["Tắt cổng này"])
        self.assertIn("o-cong=Gi0%2F5", found["Tắt cổng này"])
        self.assertIn("#loi=port%7CGi0%2F5", found["Xem cổng Gi0/5"])


class CulpritTests(AlertTestCase):
    def setUp(self):
        super().setUp()
        self.flow = self.incident(self.switch, "x", kind=Kind.FLOW, item="Gi0/5")
        self.url = f"/su-co/{self.flow.pk}/may-gay-ra"

    def talk(self, *rows):
        patch = mock.patch.object(store, "talkers", return_value=list(rows))
        self.asked = patch.start()
        self.addCleanup(patch.stop)

    def firewall(self):
        return Device.objects.create(
            name="FW-KHO", kind="firewall", site=self.site, mgmt_ip="10.0.0.254"
        )

    def test_machines_are_ranked_and_placed(self):
        self.firewall()
        pc = Device.objects.create(name="PC-KT", kind="other", site=self.site, mgmt_ip="10.0.0.50")
        Link.objects.create(a=pc, a_port="eth0", b=self.switch, b_port="Gi0/5")
        self.talk(
            ("10.0.0.50", "142.250.1.1", 6e8),
            ("203.0.113.7", "10.0.0.60", 1e8),
            ("10.0.0.50", "8.8.8.8", 3e8),
        )
        one, two = culprits.hosts(self.flow)
        self.assertEqual((one.device, round(one.share), one.peer), (pc, 90, "142.250.1.1"))
        self.assertEqual((one.switch, one.port), (self.switch, "Gi0/5"))
        self.assertEqual((two.address, two.device), ("10.0.0.60", None))
        look = self.asked.call_args.args[0]
        self.assertEqual(look.addresses, ("10.0.0.254",))
        page = self.client.get(self.url)
        self.assertContains(page, "PC-KT")
        self.assertContains(page, "SW-KHO, Gi0/5")

    def test_forged_log_lines_do_not_break_the_page(self):
        self.firewall()
        forged = [(text, f"{text}2", 9e8) for text in ("abc", "1:2:zz", "<script>", "fe80::1%x")]
        self.talk(*forged, ("10.0.0.50", "8.8.8.8", 3e8))
        self.assertEqual([host.address for host in culprits.hosts(self.flow)], ["10.0.0.50"])
        self.assertContains(self.client.get(self.url), "10.0.0.50")

    def test_says_why_nothing_is_found(self):
        self.talk()
        self.assertContains(self.client.get(self.url), "chưa có tường lửa")
        self.firewall()
        self.assertContains(self.client.get(self.url), "forward traffic")
        for error, text in ((store.StoreDown, "nhat-ky"), (store.TooWide, "thử lại sau")):
            self.asked.side_effect = error
            self.assertContains(self.client.get(self.url), text)


class LearningTests(SimpleTestCase):
    def test_days_left(self):
        prometheus = FakePrometheus(self)
        now = 1_800_000_000
        self.assertEqual(flows.days_left(now), 7)
        for days, left in ((0, 7), (3, 4), (7, 0)):
            values = [[now - day * 86400, 5] for day in range(days, -1, -1)]
            prometheus.rows = {"eve:port:in_bps": [({}, values)]}
            self.assertEqual(flows.days_left(now), left)
