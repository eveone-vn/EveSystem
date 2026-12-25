import tempfile
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from time import monotonic
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from accounts.tests.helpers import PASSWORD as LOGIN
from accounts.tests.helpers import code_for
from alerts.models import Message
from audit.models import AuditEvent
from brain.models import Entry
from configs import compare, devices, files, runner
from configs.models import ConfigCopy, ConfigRun, ConfigText
from connect.models import DeviceAccount, HostKey
from connect.tests.device import PASSWORD, USER, FakeDevice
from connect.tests.test_accounts import READ, ConnectTestCase
from ipam.models import ArpSeen
from vault import filekey

Platform = DeviceAccount.Platform
MIKROTIK = """# 2026-12-24 02:10:00 by RouterOS 7.24.8
# system id = GlU5JA2vZ6E
/interface bridge
add name=lan comment="{note}"
/ip ipsec identity
add peer=truso secret={secret}
/ip firewall filter
add chain=input action=accept protocol=tcp dst-port=22 src-address={source}
add chain=input action=drop in-interface-list=WAN
"""
EXPORT = "/export show-sensitive"


def mikrotik(note="mang noi bo", secret="Khoa-VPN-88", source="10.10.0.0/24"):
    return MIKROTIK.format(note=note, secret=secret, source=source)


class ConfigTestCase(ConnectTestCase):
    def setUp(self):
        super().setUp()
        self.router = FakeDevice(self)
        self.router.answers[EXPORT] = mikrotik()
        self.fw.mgmt_ip = "127.0.0.1"
        self.fw.save()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(override_settings(CONFIG_ROOT=root.name))
        filekey.forget()
        self.vault.data[filekey.KEY_PATH] = b64encode(b"k" * 32).decode()
        self.pool = ThreadPoolExecutor(2)
        self.addCleanup(self.pool.shutdown)

    def add_reader(self, platform=Platform.MIKROTIK, trusted=True, **data):
        fields = {"username": USER, "password": PASSWORD, "port": self.router.port}
        self.client.post(f"{self.url}/them", READ | fields | {"platform": platform} | data)
        account = DeviceAccount.objects.get(purpose=data.get("purpose", "read"))
        if trusted and not HostKey.objects.exists():
            key = self.router.host_key
            HostKey.objects.create(
                device=self.fw,
                port=self.router.port,
                kind=key.get_name(),
                fingerprint=key.fingerprint,
                confirmed_by=self.user,
            )
        return account

    def read(self, why="tay", what="cau-hinh"):
        run = ConfigRun.objects.create(device=self.fw, why=why, what=what)
        runner.work(self.pool)
        run.refresh_from_db()
        return run


class SharedTextTests(ConfigTestCase):
    """Bản đưa vào Second Brain: tìm được, không còn bí mật nào."""

    def kept(self):
        rows = [*ConfigText.objects.all(), *Entry.objects.filter(kind="config")]
        return "\n".join(row.text if isinstance(row, ConfigText) else row.body for row in rows)

    def test_found_without_the_secret(self):
        self.add_reader()
        self.read()
        self.assertIn("dst-port=22 src-address=10.10.0.0/24", self.kept())
        self.assertNotIn("Khoa-VPN-88", self.kept())
        page = self.client.get(f"/second-brain/cau-hinh/{self.fw.pk}")
        self.assertContains(page, "src-address=10.10.0.0/24")
        self.assertNotContains(page, "Khoa-VPN-88")
        self.assertContains(page, f"/cong/cau-hinh/{self.fw.pk}")
        self.router.answers[EXPORT] = mikrotik(source="10.99.0.0/24")
        self.read()
        self.assertNotIn("10.10.0.0/24", self.kept())
        self.assertIn("10.99.0.0/24", self.kept())

    def test_old_copies_are_shared_on_the_next_read(self):
        self.add_reader()
        self.read()
        ConfigText.objects.all().delete()
        self.assertEqual(self.kept(), "")
        self.assertEqual(self.read().result, "giong")
        self.assertIn("10.10.0.0/24", self.kept())

    def test_long_text_is_cut_at_a_line(self):
        with mock.patch.object(ConfigText, "MOST", 80):
            runner.keep(self.fw, mikrotik().encode(), platform=Platform.MIKROTIK)
        kept = ConfigText.objects.get()
        self.assertTrue(kept.is_cut)
        self.assertTrue(kept.text.endswith('comment="mang noi bo"'), kept.text)
        self.assertIn("chỉ tìm được trong phần đầu", self.kept())

    def test_dhcp_pool_is_learnt_from_the_copy(self):
        text = "\n/ip pool\nadd name=p ranges=10.10.0.10-10.10.0.59\n"
        text += "/ip dhcp-server\nadd address-pool=p interface=bridge name=lan\n"
        runner.keep(self.fw, (mikrotik() + text).encode(), platform=Platform.MIKROTIK)
        self.assertEqual(self.fw.dhcp_pool.size, 50)

    def test_binary_file_has_no_text(self):
        runner.keep(self.fw, mikrotik().encode(), platform=Platform.MIKROTIK)
        runner.keep(self.fw, b"\0\1", is_text=False)
        self.assertEqual(self.kept(), "")


class ReadTests(ConfigTestCase):
    def test_only_a_changed_config_makes_a_new_copy(self):
        self.add_reader()
        first = self.read()
        self.assertEqual((first.result, first.error), ("moi", ""))
        self.assertTrue(first.copy.is_first)
        # Chỉ khác giờ ở dòng đầu thì không phải là thay đổi.
        self.router.answers[EXPORT] = mikrotik().replace("02:10:00", "03:33:33")
        same = self.read()
        self.assertEqual((same.result, same.copy), ("giong", first.copy))
        self.router.answers[EXPORT] = mikrotik(source="10.0.0.0/8", secret="Khoa-VPN-99")
        copy = self.read().copy
        self.assertEqual((copy.added, copy.removed, copy.secrets), (1, 1, 1))
        self.assertEqual(copy.what_changed, "Thêm 1 dòng, bỏ 1 dòng, đổi 1 bí mật")
        self.assertTrue(copy.needs_look)
        self.assertEqual(self.router.commands, [EXPORT] * 3)

    def test_files_on_disk_are_encrypted_and_tied_to_their_row(self):
        self.add_reader()
        copy = self.read().copy
        raw = files.path_of(copy).read_bytes()
        self.assertNotIn(b"ipsec", raw)
        self.assertEqual(files.read(copy).decode(), mikrotik())
        other = ConfigCopy(device=self.fw)
        files.path_of(copy).rename(files.path_of(other))
        with self.assertRaises(files.FileBroken):
            files.read(other)

    def test_unknown_or_changed_host_key_stops_before_the_password(self):
        account = self.add_reader(trusted=False)
        self.assertIn("Chưa xác nhận khoá máy chủ", self.read().error)
        key = HostKey.objects.create(
            device=self.fw,
            port=account.port,
            kind=self.router.host_key.get_name(),
            fingerprint="SHA256:khac",
            confirmed_by=self.user,
        )
        self.assertIn("Khoá máy chủ SSH đã đổi", self.read().error)
        self.assertEqual(self.router.tried, [])
        key.refresh_from_db()
        self.assertEqual(key.refused, self.router.host_key.fingerprint)
        self.assertEqual(Message.objects.count(), 1)

    def test_paged_screen_of_a_firewall_is_read_whole(self):
        lines = [f"    edit {n}" for n in range(60)]
        text = "\n".join(
            ["config system global", "    set hostname FW", "end", "config firewall policy", *lines]
        )
        self.router.prompt = "FW # "
        self.router.pages = 20
        self.router.answers |= {
            "show": text,
            "get system arp": "10.10.0.7   0  52:55:0a:00:02:02 lan",
        }
        self.add_reader(Platform.FORTIGATE, reads_arp="on")
        run = self.read()
        self.assertEqual(run.error, "")
        self.assertEqual(files.read(run.copy).decode().strip(), text)
        # Không được sửa gì trên thiết bị, kể cả tắt chia trang.
        self.assertNotIn(b"config", self.router.typed)
        self.assertNotIn(b"set", self.router.typed)
        self.assertEqual(self.read(what="arp").error, "")
        self.assertEqual(ArpSeen.objects.get().mac, "52:55:0A:00:02:02")

    def test_switch_that_needs_enable(self):
        self.router.answers["show running-config"] = "hostname sw1\ninterface vlan 10\n" * 3
        self.add_reader(Platform.CISCO_IOS, has_enable="on", enable="mo-khoa")
        self.router.prompt = "sw1#"
        run = self.read()
        self.assertEqual(run.error, "")
        self.assertIn("interface vlan 10", files.read(run.copy).decode())

    def test_linux_reads_only_the_listed_files(self):
        self.router.answers |= {
            "ls -1d -- /etc/hosts": "/etc/hosts\n",
            "cat -- '/etc/hosts'": "127.0.0.1 localhost may-chu-thu-nghiem\n",
            "ls -1d -- /etc/net/*.conf": "/etc/net/a.conf\n/etc/net/b.conf\n",
            "cat -- '/etc/net/a.conf'": "a = 1\n",
            "cat -- '/etc/net/b.conf'": "b = 2\n",
        }
        self.add_reader(Platform.LINUX, files="/etc/hosts\n/etc/net/*.conf")
        text = files.read(self.read().copy).decode()
        self.assertIn("### /etc/net/b.conf\nb = 2", text)
        # Ngoài 5 lệnh trên còn: tìm file cài đặt SSH, đoạn xem trạng thái bảo mật.
        self.assertEqual(len(self.router.commands), 7)

    def test_file_paths_cannot_carry_a_command(self):
        for bad in ("/etc/a;reboot", "/etc/$(id)", "etc/hosts", "/etc/a'b", "/etc/`id`"):
            page = self.client.post(
                f"{self.url}/them", READ | {"platform": Platform.LINUX, "files": bad}
            )
            self.assertContains(page, "phải bắt đầu bằng /")
        self.assertEqual(DeviceAccount.objects.count(), 0)

    def test_errors_do_not_stop_other_devices_and_never_show_content(self):
        self.add_reader()
        self.router.answers[EXPORT] = "ngắn"
        self.assertEqual(self.read().error, "Thiết bị trả về cấu hình rỗng")
        other = self.add_device(name="SW-KHAC", mgmt_ip="10.9.9.9")
        self.router.answers[EXPORT] = mikrotik()
        runs = [ConfigRun.objects.create(device=d, why="tay") for d in (other, self.fw)]
        runner.work(self.pool)
        for run in runs:
            run.refresh_from_db()
        self.assertEqual([run.result for run in runs], ["loi", "moi"])


class NightTests(ConfigTestCase):
    def at(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))

    def test_once_a_night_then_one_retry_then_a_message(self):
        self.add_reader(reads_arp="on")
        runner.plan_night(self.at(24, 1))
        self.assertEqual(ConfigRun.objects.count(), 0)
        runner.plan_night(self.at(24, 2, 11))
        runner.plan_night(self.at(24, 2, 12))
        self.assertEqual({r.what for r in ConfigRun.objects.all()}, {"cau-hinh", "arp"})
        ConfigRun.objects.filter(what="arp").update(done_at=self.at(24, 2, 12), result="giong")
        run = ConfigRun.objects.get(what="cau-hinh")
        run.done_at, run.result, run.error = self.at(24, 2, 12), "loi", "Không trả lời"
        runner._close(run)
        ConfigRun.objects.filter(pk=run.pk).update(done_at=self.at(24, 2, 12))
        self.assertEqual(Message.objects.count(), 0)
        runner.plan_night(self.at(24, 2, 30))
        self.assertEqual(ConfigRun.objects.count(), 2)
        runner.plan_night(self.at(24, 2, 45))
        again = ConfigRun.objects.waiting().get()
        again.result, again.error = "loi", "Không trả lời"
        runner._close(again)
        runner.plan_night(self.at(24, 9))
        self.assertEqual(ConfigRun.objects.count(), 3)
        self.assertIn("chưa đọc được cấu hình", Message.objects.get().subject)
        # Tắt VM cả đêm thì sáng bật lên vẫn đọc bù.
        runner.plan_night(self.at(25, 8))
        self.assertEqual(ConfigRun.objects.waiting().count(), 2)

    def test_old_copies_go_away_but_the_newest_stays(self):
        self.add_reader()
        old = self.read().copy
        self.router.answers[EXPORT] = mikrotik(note="khac")
        new = self.read().copy
        ConfigCopy.objects.update(last_seen=timezone.now() - timedelta(days=400))
        runner.drop_old()
        self.assertEqual(list(ConfigCopy.objects.all()), [new])
        self.assertFalse(files.path_of(old).exists())
        self.assertTrue(files.path_of(new).exists())

    def test_pinned_copies_never_go_away(self):
        self.add_reader()
        old = self.read().copy
        self.router.answers[EXPORT] = mikrotik(note="khac")
        self.read()
        self.client.post(f"/backup-thiet-bi/ban/{old.pk}/ghim", {"ghim": "1", "note": "Chạy ổn"})
        ConfigCopy.objects.update(last_seen=timezone.now() - timedelta(days=400))
        runner.drop_old()
        self.assertEqual(ConfigCopy.objects.count(), 2)
        self.assertContains(self.client.get(f"/backup-thiet-bi/{self.fw.pk}"), "Chạy ổn")
        self.client.post(f"/backup-thiet-bi/ban/{old.pk}/ghim")
        runner.drop_old()
        self.assertEqual(ConfigCopy.objects.count(), 1)

    def test_urgent_runs_do_not_wait_for_a_busy_night(self):
        self.add_reader()
        others = [self.add_device(name=f"SW-{n}", mgmt_ip="127.0.0.1") for n in range(4)]
        for device in others:
            ConfigRun.objects.create(device=device, why="dem")
        urgent = ConfigRun.objects.create(device=self.fw, why="truoc")
        started = []
        ready = [mock.Mock(device_id=device.pk, platform="") for device in (*others, self.fw)]
        desk = runner.Desk(mock.Mock(submit=lambda *_: started.append(1) or mock.Mock()))
        with (
            mock.patch.object(runner, "accounts", return_value=ready),
            mock.patch.object(runner, "target_of"),
            mock.patch.object(runner, "WORKERS", 3),
        ):
            desk.take()
            self.assertEqual([run.pk for run, _ in desk.going.values()], [urgent.pk])
            ConfigRun.objects.filter(pk=urgent.pk).delete()
            desk.going.clear()
            desk.take()
        self.assertEqual(len(desk.going), 1)


class ListTests(ConfigTestCase):
    """Trang Backup thiết bị."""

    def row(self):
        rows = {
            row["device"].pk: row for row in self.client.get("/backup-thiet-bi").context["rows"]
        }
        return rows[self.fw.pk]["state"]

    def test_says_what_is_wrong_with_each_device(self):
        self.assertEqual(self.row(), "Chưa khai tài khoản")
        self.add_reader()
        self.assertEqual(self.row(), "Chờ lần backup đầu tiên")
        self.read()
        self.assertEqual(self.row(), "Đạt")
        ConfigCopy.objects.update(last_seen=timezone.now() - timedelta(hours=27))
        self.assertEqual(self.row(), "Bản đã cũ")
        self.router.answers = {}
        self.read()
        self.assertEqual(self.row(), "Lần gần nhất lỗi")
        page = self.client.get("/backup-thiet-bi?xem=can-xem")
        self.assertContains(page, "không đủ quyền")
        self.assertNotContains(self.client.get("/backup-thiet-bi?xem=dat"), self.fw.name)

    def test_backup_everything_now(self):
        self.add_reader()
        self.client.post("/backup-thiet-bi/tat-ca")
        self.client.post("/backup-thiet-bi/tat-ca")
        self.assertEqual(ConfigRun.objects.get().why, "ca-loat")
        page = self.client.get(f"/backup-thiet-bi/{self.fw.pk}")
        self.assertContains(page, "Backup tất cả, trung")


class PageTests(ConfigTestCase):
    def two_copies(self):
        self.add_reader()
        old = self.read().copy
        self.router.answers[EXPORT] = mikrotik(source="10.0.0.0/8", secret="Khoa-VPN-99")
        return old, self.read().copy

    def test_compare_page_never_shows_a_secret(self):
        _, new = self.two_copies()
        page = self.client.get(new.get_absolute_url())
        self.assertContains(page, "Đổi 1 bí mật")
        self.assertContains(page, "src-address=10.0.0.0/8")
        self.assertContains(page, "Chưa có phiếu")
        whole = self.client.get(f"/cong/cau-hinh/{self.fw.pk}?ca-file=1")
        for answer in (page, whole):
            self.assertNotContains(answer, "Khoa-VPN")
            self.assertContains(answer, compare.DOTS)

    def test_big_file_is_kept_but_not_compared(self):
        old, new = self.two_copies()
        with mock.patch.object(compare, "MAX_TEXT", 50):
            for query in ("", "&ca-file=1"):
                page = self.client.get(new.get_absolute_url() + query)
                self.assertContains(page, "File lớn hơn 2 MB nên không so sánh")
                self.assertNotContains(page, 'class="diff"')
            self.router.answers[EXPORT] = mikrotik(source="10.9.0.0/16")
            third = self.read().copy
        self.assertEqual((third.added, third.what_changed), (0, "File khác bản trước"))

    def test_download_needs_password_and_code_then_tells(self):
        _, new = self.two_copies()
        url = f"/cong/cau-hinh/ban/{new.pk}/tai"
        self.clear_wait()
        data = {"what": "chu", "reason": "Khôi phục thiết bị", "password": "sai"}
        data["code"] = code_for(self.device)
        self.assertNotIn("Content-Disposition", self.client.post(url, data).headers)
        answer = self.client.post(url, data | {"password": LOGIN})
        self.assertEqual(answer.content.decode(), self.router.answers[EXPORT])
        self.assertIn(".rsc", answer.headers["Content-Disposition"])
        self.assertEqual(AuditEvent.objects.filter(action="reveal").count(), 1)
        self.assertIn("vừa có người xem", Message.objects.get(kind="security").subject)

    def test_ask_button_reuses_the_waiting_request(self):
        self.add_reader()
        url = f"/thiet-bi/{self.fw.pk}/luu-cau-hinh"
        self.assertContains(self.client.post(url), "Đang đọc thiết bị")
        self.client.post(url)
        run = ConfigRun.objects.get()
        runner.work(self.pool)
        self.assertContains(self.client.get(f"/cau-hinh/lan/{run.pk}"), "Đã lưu bản mới")
        self.assertContains(self.client.get(self.fw.get_absolute_url()), "Backup cấu hình: 1")

    def test_upload_a_binary_backup(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        data = bytes(range(256)) * 20
        for _ in range(2):
            self.client.post(
                f"/cong/cau-hinh/{self.fw.pk}/nap",
                {"file": SimpleUploadedFile("sao-luu.unf", data), "note": "UniFi 9"},
            )
        copy = ConfigCopy.objects.get()
        self.assertEqual((copy.is_text, copy.file_name), (False, "sao-luu.unf"))
        self.assertEqual(files.read(copy), data)
        self.assertContains(self.client.get(copy.get_absolute_url()), "file nhị phân")

    def test_mark_as_reviewed_only_goes_back_inside(self):
        _, new = self.two_copies()
        url = f"/cau-hinh/ban/{new.pk}/da-xem"
        answer = self.client.post(url, {"ve": "https://example.com/"})
        self.assertEqual(answer.url, self.fw.get_absolute_url())
        new.refresh_from_db()
        self.assertEqual(new.reviewed_by, self.user)

    def test_only_super_admin(self):
        old, _ = self.two_copies()
        self.set_admin(False)
        for url in (
            old.get_absolute_url(),
            f"/cong/cau-hinh/ban/{old.pk}/tai",
            f"/cong/cau-hinh/{self.fw.pk}/nap",
            "/thay-doi",
            "/thay-doi/them",
        ):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(f"/thiet-bi/{self.fw.pk}/luu-cau-hinh").status_code, 403)
        self.assertNotContains(self.client.get(self.fw.get_absolute_url()), "Cấu hình đã lưu")

    def test_vault_down_shows_a_sentence(self):
        _, new = self.two_copies()
        filekey.forget()
        with mock.patch.object(filekey, "vault", side_effect=runner.VaultProblem("x")):
            self.assertContains(self.client.get(new.get_absolute_url()), "chưa sẵn sàng")


class TextTests(SimpleTestCase):
    def test_wrapped_mikrotik_line_is_joined_before_masking(self):
        """RouterOS ngắt dòng ngay sau secret=, phần bí mật rơi xuống dòng dưới."""
        text = "/ppp secret\nadd name=kho password=\\\n    Mat-Khau-Rat-Dai service=l2tp\n"
        shown = "\n".join(compare.masked_lines(devices.comparable(Platform.MIKROTIK, text)))
        self.assertNotIn("Mat-Khau", shown)
        self.assertIn("service=l2tp", shown)

    def test_fortigate_encrypts_again_each_time_without_a_difference(self):
        one, two = (
            devices.comparable(Platform.FORTIGATE, f"set password ENC {text}\n")
            for text in ("AAAAbbbbCCCC1111", "ZZZZyyyyXXXX2222")
        )
        self.assertEqual(one, two)

    def test_policy_names_are_not_secrets(self):
        line = '/user group add name=doc policy="ssh,read,!write,!password,!sensitive"'
        self.assertEqual(compare.masked_lines(line), [line])
        hidden = compare.masked_lines(f"{line} password=Bi-Mat-Thu-9")[0]
        self.assertNotIn("Bi-Mat-Thu-9", hidden)

    def test_many_repeated_lines_stay_fast(self):
        old = [str(i % 150) for i in range(12_000)]
        new = [str(i * 7 % 150) for i in range(12_000)]
        start = monotonic()
        compare.count("\n".join(old), "\n".join(new))
        self.assertLess(monotonic() - start, 5)
        # Dòng lặp nhiều nằm quanh một dòng riêng vẫn được ghép đúng.
        block = ["next", "set action accept", "edit"]
        old = [line for i in range(100) for line in [*block, f"may {i}"]]
        new = [*old[:200], *block, "may moi", *old[200:]]
        self.assertEqual(compare.count("\n".join(old), "\n".join(new)), (4, 0, 0))

    def test_last_empty_line_is_not_a_change(self):
        self.assertEqual(compare.count("a\nb\n", "a\nb"), (0, 0, 0))

    def test_doubtful_line_is_hidden_whole(self):
        odd = "blob x9Kd83mQpL20vNz71TgRb4Ww"
        self.assertEqual(compare.masked_lines(f"mtu 1500\n{odd}"), ["mtu 1500", compare.WHOLE])

    def test_multi_line_key_keeps_the_line_count(self):
        body = "\n".join(["MIIEabc"] * 5)
        text = f"a\n-----BEGIN PRIVATE KEY-----\n{body}\n-----END PRIVATE KEY-----\nb"
        shown = compare.masked_lines(text)
        self.assertEqual((len(shown), shown[-1]), (len(text.split("\n")), "b"))
        self.assertNotIn("MIIE", "".join(shown))

    def test_far_apart_changes_are_shown_with_their_surroundings(self):
        old = [f"dong {n}" for n in range(100)]
        new = [*old]
        new[10], new[80] = "mot", "hai"
        rows, is_cut = compare.rows("\n".join(old), "\n".join(new))
        self.assertEqual([r.kind for r in rows].count("nhay"), 2)
        self.assertEqual((len(rows), is_cut), (2 + 2 * 8, False))
        self.assertEqual(next(r.number for r in rows if r.text == "hai"), 81)

    def test_arp_tables_of_each_vendor(self):
        cases = {
            "0 DC address=10.0.2.2 mac-address=52:55:0A:00:02:02 interface=ether1": "10.0.2.2",
            "Internet  10.0.0.5   12   5055.0a00.0202  ARPA   Vlan10": "10.0.0.5",
            "10.0.0.6    505500-0a0202 dynamic  1/1": "10.0.0.6",
            "10.0.0.7 dev eth0 lladdr 52:55:0a:00:02:02 REACHABLE": "10.0.0.7",
        }
        for line, address in cases.items():
            self.assertEqual(list(devices.parse_arp(line)), [address], line)
        for line in (
            "10.0.0.8 dev eth0 FAILED",
            "Internet 10.0.0.9 0 Incomplete ARPA",
            "10.0.0.255 dev eth0 lladdr ff:ff:ff:ff:ff:ff PERMANENT",
        ):
            self.assertEqual(devices.parse_arp(line), {}, line)


class NoiseTests(SimpleTestCase):
    """Dòng thiết bị tự thêm không được tính là có người sửa."""

    def test_default_key_store_of_routeros(self):
        own = "/system keymat-provider\nadd app-name=x name=default type=local\n"
        text = mikrotik()
        self.assertEqual(
            devices.comparable(Platform.MIKROTIK, text + own),
            devices.comparable(Platform.MIKROTIK, text),
        )
        mine = own.replace("name=default", "name=cua-toi")
        self.assertIn("cua-toi", devices.comparable(Platform.MIKROTIK, text + mine))
