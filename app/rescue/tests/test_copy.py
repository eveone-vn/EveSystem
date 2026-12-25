import json
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth.hashers import make_password
from django.test import override_settings
from django.utils import timezone

from alerts.models import Message
from connect.tests.device import PASSWORD, USER, FakeDevice
from rescue import copier, google, rclone
from rescue.models import Archive, Place, Rescue, Trip

from .test_archive import PAGE, SECRET, RescueTestCase

CLIENT = "123-abc.apps.googleusercontent.com"


class CopyTestCase(RescueTestCase):
    def setUp(self):
        super().setUp()
        self.lock()
        Rescue.objects.update(password_hash=make_password(SECRET))
        self.kho, self.state = self.root / "kho", self.root / "trang-thai"
        self.kho.mkdir()
        self.state.mkdir()
        (self.kho / "config").write_text("restic")
        self.enterContext(override_settings(REPO_ROOT=self.kho, BACKUP_STATE_DIR=self.state))
        self.publish()
        (self.root / "a.7z").write_text("x")
        Archive.objects.create(name="a.7z", built_at=timezone.now(), size=1, devices=1)
        self.calls = []
        self.enterContext(mock.patch.object(copier, "call", self._call))
        self.enterContext(mock.patch.object(copier, "obscure", lambda text: "xx"))
        self.enterContext(mock.patch.object(copier, "KNOWN_HOSTS", self.root / "may-chu"))
        self.problem = None
        self.days = []

    def publish(self, running=False, last_run=100, last_success=100):
        data = {"running": running, "last_run": last_run, "last_success": last_success}
        (self.state / "backup.json").write_text(json.dumps(data))

    def code(self):
        return {"xac-minh": "1", "code": self.proof()["code"]}

    def _call(self, arguments, settings, seconds=0):
        self.calls.append((arguments, settings))
        if self.problem and arguments[0] == "sync":
            raise rclone.CopyProblem(self.problem)
        if arguments[0] == "lsf":
            return rclone.Result(out="".join(f"{day}/\n" for day in self.days))
        return rclone.Result(2, 1000)

    def did(self, verb):
        return [arguments for arguments, _ in self.calls if arguments[0] == verb]


class NasTests(CopyTestCase):
    def setUp(self):
        super().setUp()
        self.nas = FakeDevice(self)
        self.nas.folders.add("/EveBackup")
        self.copier = copier.Copier("nas")

    def save(self, **data):
        fields = {"host": "127.0.0.1", "port": self.nas.port, "username": USER}
        fields |= {"secret": PASSWORD, "folder": "/EveBackup", "has_repo": "on"}
        return self.client.post(f"{PAGE}/nas", fields | self.proof() | data)

    def do(self, action, **data):
        proof = self.code() if action in ("khoa", "ngat") else {}
        return self.client.post(f"{PAGE}/nas/lam", {"viec": action} | proof | data)

    def place(self):
        return Place.objects.get(kind="nas")

    def start(self):
        self.save()
        self.copier.tick()
        self.do("khoa", khoa=self.place().new_key)
        self.copier.tick()

    def test_key_is_confirmed_before_password_is_sent(self):
        self.assertRedirects(self.save(), PAGE)
        self.copier.tick()
        self.assertEqual(self.place().state, "khoa")
        self.assertEqual(self.nas.tried, [])
        self.assertContains(self.client.get(PAGE), self.nas.host_key.fingerprint)
        self.do("khoa", khoa="khac")
        self.assertEqual(self.place().key_text, "")
        # Chưa có mã MFA thì chỉ hiện trang hỏi mã, khoá chưa được tin.
        page = self.client.post(f"{PAGE}/nas/lam", {"viec": "khoa", "khoa": self.place().new_key})
        self.assertContains(page, self.nas.host_key.fingerprint)
        self.assertEqual(self.place().key_text, "")
        wrong = {"viec": "khoa", "khoa": self.place().new_key, "xac-minh": "1", "code": "000000"}
        self.assertContains(self.client.post(f"{PAGE}/nas/lam", wrong), "Mã chưa đúng")
        self.assertEqual(self.place().key_text, "")
        self.do("khoa", khoa=self.place().new_key)
        self.copier.tick()
        self.assertEqual(self.place().state, "tot")
        self.assertEqual(self.nas.tried, [PASSWORD])
        self.assertEqual(self.nas.removed, ["/EveBackup/eve-thu-ghi.txt"])

    def test_copies_checks_and_keeps_replaced_files(self):
        self.start()
        self.copier.tick()
        syncs = self.did("sync")
        self.assertEqual(
            [line[2] for line in syncs], ["NOI:/EveBackup/cuu-ho", "NOI:/EveBackup/he-thong"]
        )
        self.assertTrue(all("/EveBackup/da-xoa/" in line[4] for line in syncs))
        checks = self.did("check")
        self.assertIn("--download", checks[0])
        self.assertIn("--size-only", checks[1])
        trip = Trip.objects.get()
        self.assertEqual((trip.files, trip.size, trip.error), (4, 2000, ""))
        self.assertContains(self.client.get(PAGE), "Chép xong, đã kiểm tra lại")
        settings = self.calls[0][1]
        self.assertEqual(settings["HOST_KEY_ALGORITHMS"], self.nas.host_key.get_name())
        self.assertIn(
            self.nas.host_key.get_base64(), Path(settings["KNOWN_HOSTS_FILE"]).read_text()
        )
        self.copier.tick()
        self.assertEqual(Trip.objects.count(), 1)

    def test_replaced_files_are_forgotten_by_the_day_they_were_replaced(self):
        today = timezone.localdate()
        self.days = [f"{today - timedelta(days=age)}" for age in (0, 30, 31, 90)] + ["ghi-chu"]
        self.start()
        self.copier.tick()
        self.assertEqual(
            [line[1] for line in self.did("purge")],
            [f"NOI:/EveBackup/da-xoa/{day}" for day in self.days[2:4]],
        )
        self.assertEqual(self.did("delete"), [])

    def test_new_archive_new_backup_or_button_starts_a_copy(self):
        self.start()
        self.copier.tick()
        place = self.place()
        later = timezone.now() + timedelta(minutes=1)
        self.assertFalse(copier.is_due(place, later))
        self.publish(last_success=int(later.timestamp()))
        self.assertTrue(copier.is_due(place, later))
        self.publish(running=True, last_success=int(later.timestamp()))
        self.assertFalse(copier.is_due(place, later))
        self.publish()
        Archive.objects.update(done_at=later)
        self.assertTrue(copier.is_due(place, later))
        Archive.objects.update(done_at=timezone.now() - timedelta(hours=1))
        self.assertFalse(copier.is_due(place, later))
        self.do("chep")
        self.assertTrue(copier.is_due(self.place(), later))

    def test_archive_finished_during_a_copy_is_copied_next(self):
        self.start()
        began = timezone.now()
        self.copier.tick()
        # Bắt đầu đóng trước lần chép, đóng xong sau lần chép.
        Archive.objects.create(
            name="b.7z", built_at=began - timedelta(seconds=5), size=1, devices=1
        )
        self.assertTrue(copier.is_due(self.place(), timezone.now()))

    def test_empty_source_never_wipes_the_copy(self):
        self.start()
        (self.root / "a.7z").unlink()
        (self.kho / "config").unlink()
        self.copier.tick()
        self.assertEqual(self.did("sync"), [])
        error = Trip.objects.get().error
        self.assertIn("Thư mục bản cứu hộ trống", error)
        self.assertIn("Không thấy kho backup hằng ngày", error)

    def test_one_broken_source_does_not_hold_back_the_other(self):
        self.start()
        self.days = ["2020-01-01"]
        cases = [
            (self.kho / "config", "cuu-ho", "Không thấy kho backup hằng ngày"),
            (self.root / "a.7z", "he-thong", "Thư mục bản cứu hộ trống"),
        ]
        for path, copied, words in cases:
            with self.subTest(copied):
                self.calls.clear()
                path.unlink()
                self.do("chep")
                self.copier.tick()
                self.assertEqual(
                    [line[2] for line in self.did("sync")], [f"NOI:/EveBackup/{copied}"]
                )
                self.assertEqual(len(self.did("check")), 1)
                trip = Trip.objects.first()
                self.assertEqual((trip.files, trip.size), (2, 1000))
                self.assertIn(words, trip.error)
                # Chưa chép đủ thì chưa tính là xong, không dọn file cũ ở nơi chép.
                self.assertIsNone(self.place().last_ok)
                self.assertEqual(self.did("purge"), [])
                path.write_text("x")

    def test_backup_started_midway_means_copy_again(self):
        self.start()
        real = self._call

        def call(arguments, settings, seconds=0):
            if arguments[0] == "sync" and arguments[2].endswith("he-thong"):
                if len(self.did("sync")) == 1:
                    self.publish(last_run=200)
            return real(arguments, settings, seconds)

        with mock.patch.object(copier, "call", call):
            self.copier.tick()
        self.assertEqual(len(self.did("sync")), 3)
        self.assertEqual(Trip.objects.get().error, "")

    def test_second_failure_sends_one_message(self):
        self.start()
        self.problem = "Nơi chép hết dung lượng"
        for _ in range(4):
            self.do("chep")
            self.copier.tick()
        self.assertEqual(Trip.objects.exclude(error="").count(), 4)
        message = Message.objects.get(subject__contains="Synology")
        self.assertIn("hết dung lượng", message.text)
        self.assertNotIn("127.0.0.1", message.text)
        self.assertFalse(copier.is_due(self.place(), timezone.now()))
        self.assertTrue(copier.is_due(self.place(), timezone.now() + copier.RETRY))

    def test_changed_key_stops_everything(self):
        self.start()
        tried = len(self.nas.tried)
        self.nas.host_key = type(self.nas.host_key).generate()
        self.do("chep")
        self.copier.tick()
        self.assertEqual(self.place().state, "khoa")
        self.assertEqual((self.did("sync"), len(self.nas.tried)), ([], tried))
        self.assertTrue(Message.objects.filter(text__contains="Khoá máy chủ SSH đã đổi").exists())
        self.assertContains(self.client.get(PAGE), "đừng xác nhận")

    def test_changed_key_after_a_failure_sends_one_message(self):
        self.start()
        self.problem = "Synology không trả lời"
        self.copier.tick()
        self.assertFalse(Message.objects.filter(subject__contains="Synology").exists())
        self.nas.host_key = type(self.nas.host_key).generate()
        self.do("chep")
        self.copier.tick()
        message = Message.objects.get(subject__contains="Synology")
        self.assertIn("Khoá máy chủ SSH đã đổi", message.text)
        self.assertIn("đã đổi", Trip.objects.first().error)

    def test_problems_are_explained(self):
        cases = [
            ({"secret": "sai"}, "không nhận tài khoản"),
            ({"folder": "/Khac"}, "Không thấy thư mục"),
        ]
        for data, words in cases:
            with self.subTest(words):
                self.save(**data)
                self.copier.tick()
                if self.place().state == "khoa":
                    self.do("khoa", khoa=self.place().new_key)
                    self.copier.tick()
                self.assertEqual(self.place().state, "loi")
                self.assertContains(self.client.get(PAGE), words)
        self.nas.can_write = False
        self.save()
        self.copier.tick()
        self.assertIn("không ghi được", self.place().error)

    def test_new_place_needs_the_password_again(self):
        self.start()
        answer = self.save(host="10.0.0.9", secret="")
        self.assertContains(answer, "phải nhập lại ô này")
        self.assertEqual(self.place().host, "127.0.0.1")
        self.assertRedirects(self.save(folder="/EveBackup/vm1", secret=""), PAGE)
        self.assertNotEqual(self.place().key_text, "")
        # Sang máy khác thì phải xác nhận khoá lại từ đầu.
        self.save(host="localhost")
        self.assertEqual(self.place().key_text, "")

    def test_nobody_changes_the_place_without_proof(self):
        self.start()
        for wrong in ({"password": "sai"}, {"code": "000000"}, {"password": "", "code": ""}):
            with self.subTest(wrong):
                self.assertEqual(self.save(folder="/Khac", **wrong).status_code, 200)
                self.assertEqual(self.place().folder, "/EveBackup")

    def test_wrong_input_is_refused(self):
        for data in (
            {"host": "-oProxyCommand=x"},
            {"host": "a b"},
            {"folder": "EveBackup"},
            {"folder": "/a/../b"},
            {"username": "a\nb"},
            {"port": "0"},
            {"secret": ""},
        ):
            with self.subTest(data):
                self.assertEqual(self.save(**data).status_code, 200)
        self.assertFalse(self.place().is_on)

    def test_turn_off_forgets_the_password(self):
        self.start()
        self.assertContains(self.client.post(f"{PAGE}/nas/lam", {"viec": "ngat"}), "Mã 6 số")
        self.assertTrue(self.place().is_on)
        self.do("ngat")
        self.assertNotIn("he-thong/chep-nas", self.vault.data)
        self.copier.tick()
        self.assertEqual(self.place().state, "tat")
        self.assertContains(self.client.get(PAGE), "Bật chép ra Synology")

    def test_needs_rescue_password_first(self):
        Rescue.objects.update(password_at=None)
        self.assertRedirects(self.client.get(f"{PAGE}/nas"), "/backup-thiet-bi/cuu-ho/mat-khau")

    def test_unknown_place(self):
        self.assertEqual(self.client.get(f"{PAGE}/khac").status_code, 404)


class DriveTests(CopyTestCase):
    def setUp(self):
        super().setUp()
        self.copier, self.answers, self.sent = copier.Copier("drive"), [], []
        self.enterContext(mock.patch.object(google, "_post", self._post))

    def _post(self, path, **values):
        self.sent.append((path, values))
        return self.answers.pop(0)

    def save(self, query="", **data):
        fields = {"client_id": CLIENT, "secret": "bi-mat", "has_repo": "on", "rescue": SECRET}
        return self.client.post(f"{PAGE}/drive{query}", fields | self.proof() | data)

    def place(self):
        return Place.objects.get(kind="drive")

    def ask(self, url="https://www.google.com/device"):
        self.answers.append(
            {"device_code": "ma-may", "user_code": "ABC-DEF", "verification_url": url}
            | {"expires_in": 1800, "interval": 1}
        )
        self.copier.tick()

    def poll(self, **answer):
        self.answers.append(answer)
        self.copier.side.poll_at = 0
        self.copier.tick()

    def test_needs_the_rescue_password_in_hand(self):
        self.assertContains(self.save(rescue="sai"), "Không đúng mật khẩu cứu hộ")
        self.assertFalse(self.place().is_on)
        self.assertContains(self.save(client_id="abc"), "Client ID có dạng")
        self.assertRedirects(self.save(rescue=SECRET.lower()), PAGE)

    def test_code_then_token_goes_only_to_the_vault(self):
        self.save()
        self.ask()
        page = self.client.get(PAGE)
        self.assertContains(page, "ABC-DEF")
        self.assertNotContains(page, "ma-may")
        self.poll(error="authorization_pending")
        self.assertEqual(self.place().state, "ma")
        self.poll(access_token="vao", refresh_token="lau-dai")
        self.assertEqual(self.place().state, "tot")
        self.assertIn("lau-dai", self.vault.data["he-thong/ma-google"])
        self.assertEqual(self.sent[0][1]["scope"], google.SCOPE)
        self.copier.tick()
        self.assertEqual(self.did("sync")[0][2], "NOI:EveSystem/cuu-ho")
        self.assertNotIn("--download", self.did("check")[0])
        self.assertEqual(self.calls[0][1]["SCOPE"], "drive.file")
        row = str(Place.objects.filter(kind="drive").values().get())
        self.assertNotIn("lau-dai", row)
        self.assertNotIn("bi-mat", row)

    def test_only_google_address_becomes_a_link(self):
        self.save()
        self.ask("javascript:alert(1)")
        self.assertEqual(self.place().code_url, "https://www.google.com/device")

    def test_refusals_are_explained_and_can_retry(self):
        self.save()
        self.ask()
        self.poll(error="access_denied")
        self.assertContains(self.client.get(PAGE), "Đã bấm từ chối")
        # Xin mã mới là chọn lại tài khoản Google nhận backup nên phải xác minh.
        for action in ("noi", "thu"):
            self.client.post(f"{PAGE}/drive/lam", {"viec": action})
            self.assertEqual(self.place().state, "loi")
        self.assertRedirects(self.save(secret=""), PAGE)
        self.ask()
        self.assertEqual(self.place().state, "ma")

    def test_linking_again_keeps_the_rest(self):
        self.save()
        self.ask()
        self.poll(access_token="vao", refresh_token="lau-dai")
        self.save(secret="")
        self.assertIsNotNone(self.place().linked_at)
        self.assertContains(self.client.get(f"{PAGE}/drive?noi=1"), "Google cấp mã mới")
        self.assertRedirects(self.save("?noi=1", secret=""), PAGE)
        self.assertIsNone(self.place().linked_at)

    def test_restart_asks_for_a_new_code(self):
        self.save()
        self.ask()
        self.copier = copier.Copier("drive")
        self.ask()
        self.assertEqual(len(self.sent), 2)

    def test_turn_off_revokes_at_google(self):
        self.save()
        self.ask()
        self.poll(access_token="vao", refresh_token="lau-dai")
        self.client.post(f"{PAGE}/drive/lam", {"viec": "ngat"} | self.code())
        self.answers.append({})
        self.copier.tick()
        self.assertEqual(self.sent[-1], ("revoke", {"token": "lau-dai"}))
        self.assertNotIn("he-thong/ma-google", self.vault.data)
        self.assertEqual((self.place().state, self.place().linked_at), ("tat", None))


class RcloneTests(CopyTestCase):
    def answer(self, code, *rows):
        text = "\n".join(json.dumps(row) for row in rows)
        return mock.patch.object(rclone, "_run", return_value=(code, "", text))

    def test_reads_the_totals(self):
        with self.answer(0, {"level": "notice", "stats": {"transfers": 3, "bytes": 99}}):
            self.assertEqual(rclone.call(["sync"], {}), rclone.Result(3, 99))

    def test_explains_errors_without_leaking(self):
        row = {"level": "error", "msg": "googleapi: Error 403: storageQuotaExceeded token=abc"}
        with (
            self.answer(1, row),
            self.assertLogs("eve.rescue"),
            self.assertRaisesMessage(rclone.CopyProblem, "Google Drive hết dung lượng"),
        ):
            rclone.call(["sync"], {})
        with (
            self.answer(7, {"level": "error", "msg": "la hoac token=abc"}),
            self.assertLogs("eve.rescue"),
            self.assertRaises(rclone.CopyProblem) as caught,
        ):
            rclone.call(["sync"], {})
        self.assertNotIn("abc", str(caught.exception))
