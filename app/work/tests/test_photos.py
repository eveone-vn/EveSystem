import zlib
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from unittest import mock

from PIL import Image

from audit.models import AuditEvent
from core import jobs
from core.pictures import MAX_BYTES
from work import photos
from work.models import Photo, Task, one_year_later

from .helpers import WorkTestCase, jpeg, upload


class PhotoTests(WorkTestCase):
    def files(self):
        return [p for p in Path(self.media).rglob("*") if p.is_file()]

    def send(self, task, *contents, **kwargs):
        files = [upload(c) for c in contents]
        return self.client.post(f"/cong-viec/{task.pk}/anh", {"photos": files}, **kwargs)

    def test_stored_photo_has_no_gps_or_hidden_data(self):
        original = jpeg(2600, 1300, gps=True, orientation=6) + b"DU-LIEU-GIAU"
        self.assertIn(b"MayAnhThu", original)
        self.assertTrue(Image.open(BytesIO(original)).getexif().get_ifd(0x8825))
        task = self.add_task()
        self.send(task, original)
        (path,) = self.files()
        content = path.read_bytes()
        for hidden in (b"Exif", b"MayAnhThu", b"DU-LIEU-GIAU"):
            self.assertNotIn(hidden, content)
        with Image.open(path) as image:
            self.assertFalse(image.getexif())
            self.assertEqual(image.size, (960, 1920))
        photo = Photo.objects.get()
        self.assertEqual((photo.width, photo.height), (960, 1920))

    def test_quick_entry_with_photos(self):
        form = self.quick() | {"photos": [upload(jpeg()), upload(jpeg())]}
        self.client.post("/ghi-nhanh", form)
        self.assertEqual(Task.objects.get().photos.count(), 2)

    def test_bad_photo_saves_nothing(self):
        png = jpeg(form="PNG")
        bad = [b"", b"khong phai anh", png, jpeg(form="TIFF"), jpeg()[:200], b"\xff\xd8\xff\xe0"]
        for content in bad:
            with self.subTest(content[:8]):
                form = self.quick() | {"photos": [upload(jpeg()), upload(content)]}
                page = self.client.post("/ghi-nhanh", form)
                self.assertContains(page, "chỉ nhận ảnh JPEG")
        self.assertFalse(Task.objects.exists())
        self.assertEqual(self.files(), [])

    def test_limits(self):
        task = self.add_task()
        self.assertContains(self.send(task, *[jpeg(20, 20)] * 6, follow=True), "tối đa 5 ảnh")
        heavy = jpeg() + b"0" * MAX_BYTES
        self.assertContains(self.send(task, heavy, follow=True), "lớn hơn 4 MB")
        # File nhẹ nhưng mở ra rất lớn.
        self.assertContains(self.send(task, jpeg(9000, 9000), follow=True), "kích thước quá lớn")
        for _ in range(4):
            self.send(task, *[jpeg(20, 20)] * 5)
        page = self.send(task, jpeg(20, 20), follow=True)
        self.assertContains(page, "tối đa 20 ảnh")
        self.assertEqual(task.photos.count(), 20)
        self.assertEqual(len(self.files()), 20)

    def test_photo_page(self):
        task = self.add_task()
        page = self.send(task, jpeg(), headers={"HX-Request": "true"})
        self.assertContains(page, 'id="anh"')
        self.assertNotContains(page, "<html")
        url = f"/anh/{Photo.objects.get().pk}"
        response = self.client.get(url)
        self.assertEqual(response.headers["Content-Type"], "image/jpeg")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        # Máy dùng chung: đăng xuất rồi thì trình duyệt không được còn giữ ảnh.
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertTrue(b"".join(response.streaming_content).startswith(b"\xff\xd8"))
        self.files()[0].unlink()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.post("/dang-xuat")
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_delete_only_while_open(self):
        task = self.add_task()
        self.send(task, jpeg(), jpeg())
        first, second = task.photos.all()
        self.client.post(f"/anh/{first.pk}/xoa")
        self.assertEqual(len(self.files()), 1)
        task.close(self.user)
        page = self.client.post(f"/anh/{second.pk}/xoa", follow=True)
        self.assertContains(page, "không xoá ảnh được")
        self.send(task, jpeg())
        self.assertEqual((task.photos.count(), len(self.files())), (2, 2))

    def test_expired_photos_are_removed_but_task_stays(self):
        task = self.add_task(closed=True)
        self.send(task, jpeg(), jpeg())
        old, new = task.photos.all()
        self.assertEqual(old.delete_on, one_year_later(self.today))
        Photo.objects.filter(pk=old.pk).update(delete_on=self.today)
        jobs.run_due()
        self.assertEqual(list(task.photos.all()), [new])
        self.assertEqual(len(self.files()), 1)
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())
        event = AuditEvent.objects.get(action="delete", object_type="ảnh")
        self.assertEqual(event.actor_name, "Hệ thống")

    def test_failed_removal_is_tried_again(self):
        task = self.add_task()
        self.send(task, jpeg(), jpeg())
        Photo.objects.update(delete_on=self.today - timedelta(days=1))
        real, calls = photos.default_storage.delete, []

        def delete(name):
            calls.append(name)
            if len(calls) == 1:
                raise PermissionError
            real(name)

        with mock.patch.object(photos.default_storage, "delete", delete):
            with self.assertRaises(OSError):
                photos.remove_expired()
        self.assertEqual((task.photos.count(), len(self.files())), (1, 1))
        photos.remove_expired()
        self.assertEqual((task.photos.count(), len(self.files())), (0, 0))

    def test_database_failure_leaves_no_file(self):
        task = self.add_task()
        with mock.patch.object(Photo, "save", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.send(task, jpeg())
        self.assertEqual(self.files(), [])

    def test_leap_day(self):
        self.assertEqual(one_year_later(date(2028, 2, 29)), date(2029, 3, 1))
        self.assertEqual(one_year_later(date(2026, 12, 23)), date(2027, 12, 23))

    def test_random_bytes_never_crash(self):
        task = self.add_task()
        good = jpeg(64, 64)
        for i in range(60):
            noise = zlib.crc32(bytes([i])).to_bytes(4, "big")
            spot = 2 + i * 9 % (len(good) - 8)
            page = self.send(task, good[:spot] + noise + good[spot + 4 :])
            self.assertEqual(page.status_code, 302)
            Photo.objects.all().delete()
