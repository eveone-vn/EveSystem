"""Bỏ nút, link, form mà người đang xem không có quyền dùng, trước khi gửi trang đi.

Chỉ để trang gọn, dễ hiểu. Bấm được hay không vẫn do access/middleware.py quyết định. Làm ở một chỗ
để mẫu viết sau này không phải nhớ hỏi quyền ở từng nút.
"""

from functools import lru_cache
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.urls import Resolver404, resolve

from .guard import can_reach

LINKS = ("href", "hx-get")
SENDS = ("hx-post", "hx-delete", "hx-put", "formaction")
BOXES = ("button", "input", "select", "textarea")


@lru_cache(maxsize=8192)
def _name(path):
    try:
        return resolve(path).url_name
    except Resolver404:
        return None


class _Trimmer(HTMLParser):
    def __init__(self, guard, page):
        super().__init__(convert_charrefs=False)
        self.guard, self.path = guard, page.path
        self.out = []
        # Thẻ đang bị bỏ cả phần bên trong, thẻ mở đã đổi thành span.
        self.dropped, self.depth = "", 0
        self.unlinked = False
        # Form của chính trang này mà người xem không được gửi.
        self.is_locked = False

    def _reaches(self, url, is_change=False):
        parts = urlsplit(url or "")
        if parts.netloc or parts.scheme or not parts.path.startswith("/"):
            return True
        name = _name(parts.path)
        # Địa chỉ con của trang này là việc của chính thứ đang xem.
        is_here = f"{parts.path}/".startswith(f"{self.path}/")
        here = self.guard.here if is_here else frozenset()
        return name is None or can_reach(self.guard.rights, name, is_change, here)

    def _is_refused(self, tag, given):
        if tag == "form" and (given.get("method") or "").lower() == "post":
            return not self._reaches(given.get("action"), True)
        return not all(
            [
                *(self._reaches(given[key]) for key in LINKS if key in given and tag != "link"),
                *(self._reaches(given[key], True) for key in SENDS if key in given),
            ]
        )

    def _drop(self, tag, closes):
        if closes:
            self.dropped, self.depth = tag, 1

    def handle_starttag(self, tag, attrs, closes=True):
        text = self.get_starttag_text()
        if self.dropped:
            self.depth += tag == self.dropped and closes
            return
        given = dict(attrs)
        if tag == "form" and "action" not in given and given.get("method", "").lower() == "post":
            self.is_locked = not self._reaches(self.path, True)
        elif self.is_locked and tag in BOXES:
            if tag == "button":
                self._drop(tag, closes)
                return
            text = text.replace(f"<{tag}", f"<{tag} disabled", 1)
        elif self._is_refused(tag, given):
            if tag == "a" and "btn" not in (given.get("class") or "").split():
                self.out.append("<span>")
                self.unlinked = True
            elif tag in ("a", "form", "button"):
                self._drop(tag, closes)
            # Khung tự tải thêm nội dung thì chỉ bỏ phần tự tải.
            elif "hx-get" in given or "hx-post" in given:
                self.out.append(text.replace("hx-get=", "data-bo=").replace("hx-post=", "data-bo="))
            return
        self.out.append(text)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs, closes=False)

    def handle_endtag(self, tag):
        if self.dropped:
            self.depth -= tag == self.dropped
            if not self.depth:
                self.dropped = ""
            return
        if tag == "form":
            self.is_locked = False
        if tag == "a" and self.unlinked:
            self.unlinked, tag = False, "span"
        self.out.append(f"</{tag}>")

    def _keep(self, text):
        if not self.dropped:
            self.out.append(text)

    def handle_data(self, data):
        self._keep(data)

    def handle_entityref(self, name):
        self._keep(f"&{name};")

    def handle_charref(self, name):
        self._keep(f"&#{name};")

    def handle_comment(self, data):
        self._keep(f"<!--{data}-->")

    def handle_decl(self, decl):
        self._keep(f"<!{decl}>")


def trim(response, guard, request):
    if (
        response.streaming
        or not response.headers.get("Content-Type", "").startswith("text/html")
        or not response.content
    ):
        return response
    worker = _Trimmer(guard, request)
    worker.feed(response.content.decode())
    worker.close()
    response.content = "".join(worker.out)
    return response
