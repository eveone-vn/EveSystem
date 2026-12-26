import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from inventory.tests.test_devices import InventoryTestCase
from work.models import Task


def jpeg(width=800, height=600, gps=False, orientation=None, color=(200, 30, 30), form="JPEG"):
    image = Image.new("RGB", (width, height), color)
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    if gps:
        exif[0x010F] = "MayAnhThu"
        exif.get_ifd(0x8825).update({1: "N", 2: (10.0, 46.0, 30.0), 3: "E", 4: (106.0, 41.0, 0.0)})
    out = BytesIO()
    image.save(out, form, **({"exif": exif} if form == "JPEG" else {}))
    return out.getvalue()


def upload(content, name="anh.jpg"):
    return SimpleUploadedFile(name, content, "image/jpeg")


class WorkTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media)
        settings = override_settings(MEDIA_ROOT=self.media)
        settings.enable()
        self.addCleanup(settings.disable)
        self.fw = self.add_device()
        self.today = timezone.localdate()

    def quick(self, **extra):
        return {
            "kind": "repair",
            "device": str(self.fw.pk),
            "title": "VPN mất kết nối",
            "day": self.today.isoformat(),
            "done": "on",
        } | extra

    def add_task(self, title="Kiểm tra tường lửa", closed=False, **extra):
        values = {"kind": "check", "device": self.fw, "site": self.hq, "assignee": self.user}
        task = Task.objects.create(title=title, **(values | extra))
        if closed:
            task.close(self.user)
        return task
