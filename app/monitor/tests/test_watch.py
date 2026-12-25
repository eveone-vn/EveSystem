import json
import tempfile
from io import BytesIO
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from core.models import JobRun
from inventory.models import Device, Site
from monitor import agent, prometheus, snmp, targets, watch
from monitor.models import Monitor


class TargetTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(override_settings(TARGET_DIR=self.folder))
        self.site = Site.objects.create(name="Trụ sở")

    def device(self, name, ip="10.0.0.1", **fields):
        device = Device.objects.create(
            name=name, kind="switch", site=self.site, mgmt_ip=ip, **fields
        )
        return Monitor.objects.create(device=device)

    def reach(self):
        return json.loads((self.folder / targets.REACH).read_text())

    def test_only_devices_being_monitored_are_listed(self):
        shown = self.device("SW-1")
        self.device("SW-KHONG-IP", ip=None)
        self.device("SW-NGUNG", is_active=False)
        off = self.device("SW-TAT")
        off.is_on = False
        off.save()
        Device.objects.create(name="SW-CHUA-BAT", kind="switch", site=self.site, mgmt_ip="10.0.0.9")
        targets.write()
        self.assertEqual(
            self.reach(),
            [
                {
                    "targets": ["10.0.0.1"],
                    "labels": {"device": str(shown.device_id), "__scrape_interval__": "30s"},
                }
            ],
        )

    def test_file_changes_only_when_list_changes(self):
        self.assertEqual(targets.write(), list(targets.build()))
        self.assertEqual(self.reach(), [])
        self.assertEqual(targets.write(), [])
        monitor = self.device("SW-1")
        self.assertEqual(targets.write(), [targets.REACH])
        monitor.device.mgmt_ip = "10.0.0.2"
        monitor.device.save()
        self.assertEqual(targets.write(), [targets.REACH])
        self.assertEqual(self.reach()[0]["targets"], ["10.0.0.2"])
        self.assertEqual({path.name for path in self.folder.iterdir()}, set(targets.build()))

    def test_command_writes_list_and_marks_itself_alive(self):
        self.device("SW-1")
        with (
            mock.patch("monitor.snmp.urlopen"),
            mock.patch.object(watch, "auth_file", snmp.AuthFile()),
            mock.patch.object(watch, "certificate_files", agent.CertificateFiles()),
            override_settings(SNMP_SECRET_DIR=self.folder, AGENT_CERT_DIR=self.folder),
            self.assertLogs("eve.monitor", "INFO"),
        ):
            call_command("chay_canh_bao", "--mot-lan")
        self.assertEqual(len(self.reach()), 1)
        self.assertTrue(JobRun.objects.filter(name=watch.WATCHER).exists())


class PrometheusTests(SimpleTestCase):
    def answer(self, body):
        return mock.patch("monitor.prometheus.urlopen", return_value=BytesIO(body))

    def test_reads_value_of_each_device(self):
        body = b'{"data": {"result": [{"metric": {"device": "7"}, "value": [1, "0.5"]}]}}'
        with self.answer(body) as opened:
            [sample] = prometheus.query('probe_success{job="ket-noi"}')
        self.assertEqual((sample.device_id, sample.value), (7, 0.5))
        self.assertIn("query=probe_success%7Bjob", opened.call_args.args[0])

    def test_unreachable_or_broken_answer_is_its_own_error(self):
        with mock.patch("monitor.prometheus.urlopen", side_effect=URLError("x")):
            with self.assertRaises(prometheus.PrometheusDown):
                prometheus.query("up")
            self.assertFalse(prometheus.is_up())
        with self.answer(b"<html>"), self.assertRaises(prometheus.PrometheusDown):
            prometheus.query("up")
