from django.contrib.auth import get_user_model

from accounts.models import AppDevice
from accounts.tests.helpers import HttpsClient, code_for
from alerts.tests.test_panel import AlertTestCase
from wall.models import Viewer, WallSession

SECRET = "mat-khau-cua-tivi-phong-it"


class WallTestCase(AlertTestCase):
    """Quản trị viên đã đăng nhập ở self.client, máy phát là self.tv, có sẵn một sự cố."""

    def setUp(self):
        super().setUp()
        self.viewer = self.new_viewer("tivi")
        self.code = AppDevice.new(self.viewer.user, confirmed=True)
        self.tv = HttpsClient()

    def new_viewer(self, name, **fields):
        user = get_user_model()(username=name, is_active=False)
        user.set_password(SECRET)
        user.save()
        return Viewer.objects.create(user=user, created_by=self.user, **fields)

    def log_in(self, client=None, number=1, **changed):
        data = {"username": "tivi", "password": SECRET, "number": number} | changed
        data.setdefault("code", code_for(self.code))
        return (client or self.tv).post("/man-hinh/vao", data)

    def open(self, client=None, number=1):
        """Mở trang màn hình, trả về khoá nằm trong trang."""
        page = (client or self.tv).get(f"/man-hinh/{number}")
        self.assertEqual(page.status_code, 200)
        return page.context["key"]

    def ask(self, key, client=None, **extra):
        return (client or self.tv).get("/man-hinh/so-lieu", headers={"X-Eve-Khoa": key}, **extra)

    @property
    def session(self):
        return WallSession.objects.latest("pk")
