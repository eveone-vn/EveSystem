from django.db import DatabaseError, connection, transaction

from accounts.tests.helpers import code_for
from audit.models import AuditEvent
from brain.models import Entry
from inventory.tests.test_devices import InventoryTestCase
from playbooks.models import Playbook

from .test_content import block_ip, read_only

BASE = "/chay-lenh/kich-ban"


def posted(content, base=0, **extra):
    """Dữ liệu biểu mẫu gửi lên khi soạn đúng nội dung này."""
    inputs, steps = content["inputs"], content["steps"]
    return {
        "name": content["name"],
        "summary": content["summary"],
        "base": base,
        "o-ten": [i["key"] for i in inputs],
        "o-hoi": [i["label"] for i in inputs],
        "o-kieu": [i["type"] for i in inputs],
        "o-chon": [", ".join(i["choices"]) for i in inputs],
        "b-hang": [s["platform"] for s in steps],
        "b-ten": [s["title"] for s in steps],
        "b-lenh": [s["command"].replace("\n", "\r\n") for s in steps],
        "b-dat": [s["expect"] for s in steps],
        "b-chu": [s["value"] for s in steps],
        "b-hoan-tac": [s["undo"] for s in steps],
        "b-khong": [s["no_undo"] for s in steps],
    } | extra


class PlaybookTests(InventoryTestCase):
    def make(self, content=None):
        response = self.client.post(f"{BASE}/them", posted(content or block_ip()))
        self.assertEqual(response.status_code, 302, response.content.decode()[-3000:])
        return Playbook.objects.latest("pk")

    def approve(self, playbook, **extra):
        # Mỗi mã chỉ dùng được một lần, xoá dấu vết để thử duyệt nhiều lần liền nhau.
        self.device.refresh_from_db()
        self.device.last_t = -1
        self.device.save()
        data = {"code": code_for(self.device), "ma-bam": playbook.latest.digest} | extra
        return self.client.post(f"{BASE}/{playbook.pk}/ban/{playbook.number}/duyet", data)

    def test_save_approve_edit(self):
        playbook = self.make()
        version = playbook.latest
        self.assertEqual((version.content, version.level), (block_ip(), "change"))
        self.assertEqual(version.refusal(), "Bản này chưa được duyệt")

        self.assertRedirects(self.approve(playbook), f"{BASE}/{playbook.pk}")
        version = playbook.latest
        self.assertEqual(version.refusal(), "")
        self.assertEqual(version.approved_by, self.user)
        self.assertTrue(AuditEvent.objects.filter(summary__startswith="Duyệt kịch bản").exists())

        # Sửa một ký tự là về chờ duyệt, bản cũ đã duyệt cũng không chạy được nữa.
        changed = block_ip(summary="Khi thấy IP lạ dò cổng.")
        self.client.post(f"{BASE}/{playbook.pk}/sua", posted(changed, base=1))
        playbook.refresh_from_db()
        self.assertEqual(playbook.number, 2)
        self.assertEqual(playbook.latest.refusal(), "Bản này chưa được duyệt")
        self.assertEqual(playbook.versions.get(number=1).refusal(), "Đã có bản mới hơn")

    def test_approve_needs_code_and_the_same_content(self):
        playbook = self.make()
        self.assertContains(self.approve(playbook, code="000000"), "Mã chưa đúng")
        self.assertEqual(self.approve(playbook, **{"ma-bam": "0" * 64}).status_code, 400)
        self.assertIsNone(playbook.latest.approved_at)
        # Bản cũ không duyệt được khi đã có bản mới.
        self.client.post(f"{BASE}/{playbook.pk}/sua", posted(block_ip(summary="Khác"), base=1))
        old = playbook.versions.get(number=1)
        self.client.post(
            f"{BASE}/{playbook.pk}/ban/1/duyet",
            {"code": code_for(self.device), "ma-bam": old.digest},
        )
        old.refresh_from_db()
        self.assertIsNone(old.approved_at)

    def test_changed_steps_are_marked(self):
        playbook = self.make()
        self.approve(playbook)
        content = block_ip()
        content["steps"].append(read_only()["steps"][0])
        self.client.post(f"{BASE}/{playbook.pk}/sua", posted(content, base=1))
        page = self.client.get(f"{BASE}/{playbook.pk}/ban/2/duyet")
        self.assertContains(page, "Mới hoặc đã sửa", 1)

    def test_versions_are_locked_in_the_database(self):
        playbook = self.make()
        pk = playbook.latest.pk
        table = "playbooks_playbookversion"
        for sql in (
            f"UPDATE {table} SET content = '{{}}' WHERE id = {pk}",
            f"UPDATE {table} SET approved_at = now(), approved_by_id = {self.user.pk}, "
            f"level = 'read' WHERE id = {pk}",
            f"DELETE FROM {table} WHERE id = {pk}",
        ):
            with self.subTest(sql=sql), self.assertRaises(DatabaseError), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql)
        self.approve(playbook)
        with self.assertRaises(DatabaseError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f"UPDATE {table} SET approved_at = now() WHERE id = {pk}")

    def test_tampered_content_does_not_run(self):
        playbook = self.make()
        self.approve(playbook)
        version = playbook.latest
        version.content["steps"][0]["command"] = "/system resource print"
        self.assertIn("mã băm", version.refusal())

    def test_banned_command_is_not_saved(self):
        content = read_only()
        content["steps"][0]["command"] = "/sys reb"
        page = self.client.post(f"{BASE}/them", posted(content))
        self.assertContains(page, "Bước 1: Lệnh cấm: system reboot")
        self.assertContains(page, "/sys reb")
        self.assertFalse(Playbook.objects.exists())

    def test_blank_rows_and_hidden_boxes_are_ignored(self):
        data = posted(block_ip())
        data["o-chon"][0] = "chu, cu"
        data["b-chu"][0] = "chữ cũ"
        for name in ("o-ten", "o-hoi", "o-kieu", "o-chon"):
            data[name].append("")
        for name in ("b-hang", "b-ten", "b-lenh", "b-chu", "b-hoan-tac", "b-khong"):
            data[name].append("")
        data["b-dat"].append("ok")
        self.client.post(f"{BASE}/them", data)
        self.assertEqual(Playbook.objects.get().latest.content, block_ip())

    def test_check_does_not_save(self):
        page = self.client.post(f"{BASE}/them", posted(block_ip(), **{"kiem-tra": "1"}))
        self.assertContains(page, "Nội dung đạt quy tắc, mức: có thay đổi")
        self.assertFalse(Playbook.objects.exists())

    def test_edit_race_and_no_change(self):
        playbook = self.make()
        url = f"{BASE}/{playbook.pk}/sua"
        self.client.post(url, posted(block_ip(summary="Hai"), base=1))
        page = self.client.post(url, posted(block_ip(summary="Ba"), base=1))
        self.assertContains(page, "vừa được lưu bản 2 ở nơi khác")
        self.client.post(url, posted(block_ip(summary="Hai"), base=2))
        playbook.refresh_from_db()
        self.assertEqual(playbook.number, 2)

    def test_same_name(self):
        self.make()
        page = self.client.post(f"{BASE}/them", posted(block_ip(name="chặn một ip")))
        self.assertContains(page, "Đã có kịch bản tên này")

    def test_try_shows_the_exact_commands(self):
        playbook = self.make()
        url = f"{BASE}/{playbook.pk}/ban/1/thu"
        data = {"hang": "mikrotik", "o-ip": "203.0.113.9", "o-ly_do": "do quet cong"}
        page = self.client.post(url, data)
        self.assertContains(page, "remove [find list=EVE-Chan address=203.0.113.9]")
        for bad in ("203.0.113.9; /system reboot", "10.0.0.1", "203.0.113.9\n", ""):
            with self.subTest(bad=bad):
                page = self.client.post(url, data | {"o-ip": bad})
                self.assertContains(page, "field-error")
                self.assertNotContains(page, "đúng từng chữ")

    def test_list_filters(self):
        self.make()
        reading = self.make(read_only())
        self.approve(reading)
        for query, names in (
            ("", {"Chặn một IP", "Xem phiên bản"}),
            ("doc", {"Xem phiên bản"}),
            ("thay-doi", {"Chặn một IP"}),
            ("cho-duyet", {"Chặn một IP"}),
            ("ngung", set()),
        ):
            page = self.client.get("/chay-lenh", {"loai": query})
            self.assertEqual({p.name for p in page.context["playbooks"]}, names)
        self.client.post(f"{BASE}/{reading.pk}/trang-thai", {"dang-dung": "0"})
        reading.refresh_from_db()
        self.assertEqual(reading.latest.refusal(), "Kịch bản đã ngừng dùng")
        self.assertContains(self.client.get("/chay-lenh?loai=ngung"), "Xem phiên bản")

    def test_second_brain_follows(self):
        playbook = self.make()
        entry = Entry.objects.get(kind="playbook", object_id=str(playbook.pk))
        self.assertIn("Chờ duyệt", entry.body)
        self.approve(playbook)
        entry = Entry.objects.get(kind="playbook", object_id=str(playbook.pk))
        self.assertIn("Đã duyệt", entry.body)
        self.assertIn("address-list add", entry.body)

    def test_pages_open(self):
        playbook = self.make()
        for url in (
            "/chay-lenh",
            f"{BASE}/them",
            f"{BASE}/{playbook.pk}",
            f"{BASE}/{playbook.pk}/sua",
            f"{BASE}/{playbook.pk}/ban/1",
            f"{BASE}/{playbook.pk}/ban/1/duyet",
        ):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get(f"{BASE}/{playbook.pk}/ban/9").status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get("/chay-lenh").status_code, 302)
