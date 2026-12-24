"""Tạo file PDF từ mẫu HTML bằng WeasyPrint."""

from io import BytesIO

from django.conf import settings
from django.template.loader import render_to_string
from weasyprint import HTML
from weasyprint.urls import URLFetcher, URLFetcherResponse

# Bản phông đủ chữ trong một file. Phông của trang web chia làm ba phần, ghép lại trong PDF thì
# nhìn đúng nhưng chép chữ, tìm chữ bị sai.
FONTS = settings.BASE_DIR / "core" / "fonts"
FONT_SCHEME = "phong-chu:"
PICTURE_SCHEME = "hinh:"


class OnlyOurFonts(URLFetcher):
    """Trình tạo PDF chỉ được đọc phông chữ có sẵn, hình mà EveSystem đưa vào.

    Không mở địa chỉ mạng hay file nào khác.
    """

    def __init__(self, pictures=None):
        super().__init__(allowed_protocols=["file"], allow_redirects=False)
        self.pictures = pictures or {}

    def fetch(self, url, headers=None):
        picture = url.removeprefix(PICTURE_SCHEME)
        if url != picture and picture in self.pictures:
            return URLFetcherResponse(
                url, self.pictures[picture], headers={"Content-Type": "image/jpeg"}
            )
        name = url.removeprefix(FONT_SCHEME)
        if url == name or name not in {path.name for path in FONTS.glob("*.ttf")}:
            raise ValueError("Không được tải tài nguyên này vào PDF")
        return super().fetch((FONTS / name).as_uri(), headers)


def render(template, context, pictures=None):
    """pictures: {tên: nội dung JPEG}, trong mẫu ghi src="hinh:<tên>"."""
    fetcher = OnlyOurFonts(pictures)
    out = BytesIO()
    HTML(string=render_to_string(template, context), url_fetcher=fetcher).write_pdf(out)
    out.seek(0)
    return out
