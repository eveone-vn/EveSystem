"""Tạo file PDF từ mẫu HTML bằng WeasyPrint."""

from io import BytesIO

from django.conf import settings
from django.template.loader import render_to_string
from weasyprint import HTML
from weasyprint.urls import URLFetcher

# Bản phông đủ chữ trong một file. Phông của trang web chia làm ba phần, ghép lại trong PDF thì
# nhìn đúng nhưng chép chữ, tìm chữ bị sai.
FONTS = settings.BASE_DIR / "core" / "fonts"
FONT_SCHEME = "phong-chu:"


class OnlyOurFonts(URLFetcher):
    """Trình tạo PDF chỉ được đọc phông chữ có sẵn, không mở địa chỉ mạng hay file nào khác."""

    def fetch(self, url, headers=None):
        name = url.removeprefix(FONT_SCHEME)
        if url == name or name not in {path.name for path in FONTS.glob("*.ttf")}:
            raise ValueError("Không được tải tài nguyên này vào PDF")
        return super().fetch((FONTS / name).as_uri(), headers)


def render(template, context):
    fetcher = OnlyOurFonts(allowed_protocols=["file"], allow_redirects=False)
    out = BytesIO()
    HTML(string=render_to_string(template, context), url_fetcher=fetcher).write_pdf(out)
    out.seek(0)
    return out
