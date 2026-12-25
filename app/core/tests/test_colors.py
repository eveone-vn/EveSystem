"""Bảng màu: chữ phải đọc được, không có màu hồng, màu tím, không viết mã màu ngoài mau.css."""

import math
import re

from django.conf import settings
from django.test import SimpleTestCase

from core.look import PALETTES

STATIC = settings.BASE_DIR / "static"
# Liên kết như href="#cac-buoc" không phải mã màu.
COLOR = re.compile(
    r"""(?<!href=["'])(?<!target=["'])#(?:[0-9a-f]{6}|[0-9a-f]{3})\b(?!-)""", re.IGNORECASE
)
# File in ra giấy, email, tem luôn nền trắng, WeasyPrint không đọc mau.css.
ON_PAPER = re.compile(r"pdf|mail|label")
READ, SEE = 4.5, 3

STATUS = ("ok", "warn", "danger", "info", "neutral")
PAIRS = [
    *((text, back, 7) for text in ["text"] for back in ("bg", "surface", "surface-2")),
    *((ink, back, READ) for ink in ("muted", "link") for back in ("bg", "surface", "surface-2")),
    *((ink, back, READ) for ink in STATUS for back in ("surface", "surface-2")),
    *((ink, f"{ink}-soft", READ) for ink in ("ok", "warn", "danger", "info")),
    ("text", "primary-soft", 7),
    ("link", "primary-soft", READ),
    ("warn", "primary-soft", READ),
    ("on-primary", "primary", READ),
    ("on-danger", "danger-fill", READ),
    ("on-warn", "warn-fill", READ),
    ("nav-text", "nav", READ),
    ("nav-text", "nav-2", READ),
    ("nav-on", "nav-2", READ),
    ("control", "surface", SEE),
    ("control", "bg", SEE),
    ("chart-1", "surface", SEE),
    ("chart-2", "surface", 2.9),
    ("chart-3", "surface", SEE),
]


def linear(code):
    parts = [int(code[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]


def contrast(one, other):
    light = [0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in map(linear, (one, other))]
    return (max(light) + 0.05) / (min(light) + 0.05)


def banned(code):
    """Góc màu OKLCH: tím từ 278 tới 335, hồng từ 335 qua 0 tới 32 khi pha trắng."""
    r, g, b = linear(code)
    long = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    mid = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    short = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    light = 0.2104542553 * long + 0.793617785 * mid - 0.0040720468 * short
    a = 1.9779984951 * long - 2.428592205 * mid + 0.4505937099 * short
    b = 0.0259040371 * long + 0.7827717662 * mid - 0.808675766 * short
    if math.hypot(a, b) < 0.02:
        return ""
    angle = math.degrees(math.atan2(b, a)) % 360
    if 278 < angle < 335:
        return "tím"
    return "hồng" if angle >= 335 or angle < 15 or (angle < 32 and light > 0.8) else ""


def shades():
    """{(bảng màu, nền): {biến: mã màu}} đúng như trình duyệt gộp các khối của mau.css."""
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "css/mau.css").read_text(), flags=re.DOTALL)
    blocks = {
        name.strip(): dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", body))
        for names, body in re.findall(r"([^{}]+)\{([^}]*)\}", css)
        for name in names.split(",")
    }
    return {
        (key, tone): blocks["[data-mau]"]
        | (blocks["[data-nen=toi]"] if tone == "toi" else {})
        | blocks[f"[data-mau={key}]"]
        | (blocks[f"[data-mau={key}][data-nen=toi]"] if tone == "toi" else {})
        for key, *_ in PALETTES
        for tone in ("sang", "toi")
    }


class ColorTests(SimpleTestCase):
    def test_text_is_readable_on_every_palette(self):
        for where, colors in shades().items():
            for ink, back, least in PAIRS:
                with self.subTest(where=where, ink=ink, back=back):
                    self.assertGreaterEqual(contrast(colors[ink], colors[back]), least)

    def test_no_pink_no_purple(self):
        for where, colors in shades().items():
            for name, code in colors.items():
                with self.subTest(where=where, name=name, code=code):
                    self.assertEqual(banned(code), "")
        # Bộ dò phải bắt được màu cấm, nếu không thì bài trên vô nghĩa.
        for code in ("#e91e8c", "#7c3aed", "#fdd5dc", "#ffc0cb", "#a855f7"):
            self.assertTrue(banned(code), code)

    def test_colors_are_written_in_one_file(self):
        pages = [*settings.BASE_DIR.glob("templates/**/*.html")]
        scripts = [item for item in STATIC.glob("js/*.js") if not re.search(r"-\d", item.name)]
        self.assertGreater(len(pages) + len(scripts), 200)
        for item in [STATIC / "css/eve.css", STATIC / "css/man-hinh.css", *scripts, *pages]:
            if ON_PAPER.search(str(item.relative_to(settings.BASE_DIR))):
                continue
            with self.subTest(item=item.name):
                self.assertEqual(COLOR.findall(item.read_text()), [])
