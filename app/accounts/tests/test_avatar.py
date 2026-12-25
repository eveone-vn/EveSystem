from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from accounts.models import Avatar
from audit.models import AuditEvent
from eve import VERSION

from .helpers import AccountTestCase


def picture(width=900, height=600, form="JPEG"):
    """Bên trái đỏ, giữa xanh, bên phải đỏ, có kèm dữ liệu ẩn."""
    image = Image.new("RGB", (width, height), "red")
    image.paste("blue", (width // 3, 0, width * 2 // 3, height))
    out = BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "MayAnhThu"
    image.save(out, form, **({"exif": exif} if form == "JPEG" else {}))
    return out.getvalue()


class AvatarTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def send(self, content):
        file = SimpleUploadedFile("anh.jpg", content, "image/jpeg")
        return self.client.post("/cai-dat/anh-dai-dien", {"photo": file}, follow=True)

    def test_change_then_delete(self):
        self.assertNotContains(self.client.get("/"), "/anh-dai-dien?v=")
        self.assertEqual(self.client.get("/anh-dai-dien").status_code, 404)
        self.assertContains(self.send(picture()), "Đã đổi ảnh đại diện")
        first = Avatar.objects.get().updated_at
        self.assertContains(self.client.get("/"), "/anh-dai-dien?v=")
        answer = self.client.get("/anh-dai-dien")
        self.assertEqual(answer.headers["Content-Type"], "image/jpeg")
        # Đăng xuất rồi thì máy không còn giữ ảnh.
        self.assertIn("no-store", answer.headers["Cache-Control"])
        self.assertNotIn(b"MayAnhThu", answer.content)
        with Image.open(BytesIO(answer.content)) as image:
            self.assertEqual(image.size, (256, 256))
            red, _, blue = image.getpixel((128, 128))
            self.assertTrue(blue > 200 and red < 60)
        # Đổi lần nữa thì địa chỉ ảnh khác đi, trình duyệt không hiện ảnh cũ.
        self.send(picture(300, 300))
        self.assertGreater(Avatar.objects.get().updated_at, first)
        self.client.post("/cai-dat/anh-dai-dien/xoa")
        self.assertFalse(Avatar.objects.exists())
        said = AuditEvent.objects.filter(action="update").values_list("summary", flat=True)
        self.assertEqual(sorted(said), ["Xoá ảnh đại diện", "Đổi ảnh đại diện", "Đổi ảnh đại diện"])

    def test_bad_file_keeps_old_picture(self):
        self.send(picture())
        old = bytes(Avatar.objects.get().content)
        svg = b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>"
        for content in (svg, picture(form="PNG"), picture()[:200]):
            self.assertContains(self.send(content), "chỉ nhận ảnh JPEG")
        self.assertContains(self.send(picture(9000, 9000)), "kích thước quá lớn")
        empty = self.client.post("/cai-dat/anh-dai-dien", follow=True)
        self.assertContains(empty, "Chọn một ảnh")
        self.assertEqual(bytes(Avatar.objects.get().content), old)

    def test_only_own_picture(self):
        other = get_user_model().objects.create_user("khac", password="mot-cau-khac-de-thu")
        Avatar.objects.create(user=other, content=b"anh-cua-nguoi-khac")
        self.assertEqual(self.client.get("/anh-dai-dien").status_code, 404)
        self.client.post("/cai-dat/anh-dai-dien/xoa")
        self.assertTrue(Avatar.objects.filter(user=other).exists())
        self.client.logout()
        for path in ("/anh-dai-dien", "/cai-dat/anh-dai-dien", "/cai-dat/anh-dai-dien/xoa"):
            answer = self.client.get(path) if path == "/anh-dai-dien" else self.client.post(path)
            self.assertIn("/dang-nhap", answer.headers["Location"])


class MenuTests(AccountTestCase):
    def test_version_needs_sign_in(self):
        self.assertNotContains(self.client.get("/dang-nhap"), VERSION)
        self.sign_in()
        self.assertContains(self.client.get("/"), f"v{VERSION}")

    def test_one_current_item(self):
        self.sign_in()
        cases = {
            "/": "Tổng quan",
            "/hom-nay": "Hôm nay",
            "/thiet-bi": "Thiết bị",
            "/dia-diem": "Thiết bị",
            "/backup/nguon/them": "Backup",
            "/cai-dat/nguong": "Cài đặt",
        }
        for path, label in cases.items():
            with self.subTest(path):
                page = self.client.get(path).content.decode()
                menu = page[page.index('class="menu ') : page.index('class="tabbar')]
                self.assertEqual(menu.count("aria-current"), 1)
                self.assertIn(label, menu.split("aria-current", 1)[1].split("</a>", 1)[0])

    def test_folded_menu_is_remembered(self):
        self.sign_in()
        self.assertNotContains(self.client.get("/"), "data-menu=")
        self.client.cookies["eve_menu"] = "gon"
        self.assertContains(self.client.get("/"), 'data-menu="gon"')
        self.client.cookies["eve_menu"] = 'x" onload="'
        self.assertNotContains(self.client.get("/"), "data-menu=")
