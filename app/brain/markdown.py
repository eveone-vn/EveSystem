"""Đổi Markdown thành HTML an toàn, hiểu [[liên kết giữa các trang]]."""

import re

import nh3
from django.utils.safestring import mark_safe
from markdown_it import MarkdownIt

LINK = re.compile(r"\[\[([^\[\]\n]{1,150})\]\]")
TAGS = set(
    "h2 h3 h4 h5 h6 p br hr strong em s code pre blockquote ul ol li a span "
    "table thead tbody tr th td".split()
)


def names(text):
    """Tên các trang được nhắc tới bằng [[tên]], theo thứ tự xuất hiện."""
    return list(dict.fromkeys(" ".join(match.split()) for match in LINK.findall(text)))


def _wiki(state, silent):
    match = LINK.match(state.src, state.pos)
    if not match:
        return False
    if not silent:
        name = " ".join(match[1].split())
        url = state.env["links"].get(name.casefold())
        tag = "a" if url else "span"
        token = state.push("wiki_open", tag, 1)
        token.attrSet("href" if url else "class", url or "missing")
        state.push("text", "", 0).content = name
        state.push("wiki_close", tag, -1)
    state.pos = match.end()
    return True


def _lower_headings(state):
    """Tiêu đề trang đã là h1 nên mọi tiêu đề trong nội dung lùi một bậc."""
    for token in state.tokens:
        if token.type.startswith("heading"):
            token.tag = f"h{min(int(token.tag[1]) + 1, 6)}"


_parser = (
    MarkdownIt("commonmark", {"html": False, "breaks": True})
    .enable(["table", "strikethrough"])
    .disable("image")
)
_parser.inline.ruler.before("link", "wiki", _wiki)
_parser.core.ruler.push("lower_headings", _lower_headings)


def render(text, links):
    """links: {tên viết thường: địa chỉ}. Tên không có trong đó hiện là trang chưa có."""
    html = _parser.render(text, {"links": links})
    # Lớp thứ hai: thư viện Markdown có lỗi thì thẻ lạ, địa chỉ javascript: vẫn bị bỏ.
    clean = nh3.clean(
        html,
        tags=TAGS,
        attributes={"a": {"href"}, "span": {"class"}},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )
    return mark_safe(clean)  # noqa: S308 (đã lọc bằng nh3 ngay trên)
