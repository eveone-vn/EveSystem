"""Tải hai danh sách công khai mỗi ngày: KEV của CISA, vòng đời sản phẩm của endoflife.date.

Chỉ container gui-tin gọi. Tên sản phẩm cần tải là cố định trong code, tải như nhau dù công ty
có thiết bị gì, nên hai trang đó không biết công ty đang dùng gì. Việc so sánh làm tại chỗ.
"""

import json
import re
from datetime import date, timedelta
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.utils import timezone

from .models import Feed
from .products import CYCLE_LISTS, PRODUCTS

KEV = "kev"
KEV_URLS = (
    "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
    # Kho GitHub chính thức của CISA, dùng khi trang trên chặn hoặc hỏng.
    "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json",
)
CYCLE_URL = "https://endoflife.date/api/v1/products/{}/"
NAMES = [KEV, *CYCLE_LISTS]

EVERY = timedelta(days=1)
RETRY = timedelta(hours=1)
# Quá lâu không tải được thì báo trên trang Bảo mật.
STALE = timedelta(days=3)
TIMEOUT = 20
MOST_BYTES = 20_000_000
CVE = re.compile(r"CVE-\d{4}-\d{4,7}")


class FeedError(Exception):
    """Nội dung là câu giải thích cho người dùng."""


class SameSite(HTTPRedirectHandler):
    """Chỉ theo chuyển hướng trong cùng trang, để không ai lái được sang địa chỉ nội bộ."""

    def redirect_request(self, request, answer, code, message, headers, url):
        old, new = urlsplit(request.full_url), urlsplit(url)
        if (new.scheme, new.netloc) != (old.scheme, old.netloc):
            return None
        return super().redirect_request(request, answer, code, message, headers, url)


urlopen = build_opener(SameSite).open


def _get(url):
    request = Request(url, headers={"User-Agent": "EveSystem", "Accept": "application/json"})  # noqa: S310 (địa chỉ cố định)
    try:
        with urlopen(request, timeout=TIMEOUT) as answer:
            raw = answer.read(MOST_BYTES + 1)
    except HTTPError as error:
        raise FeedError(f"Trang trả về mã lỗi {error.code}") from None
    except (OSError, HTTPException):
        raise FeedError("Không kết nối được. Kiểm tra đường Internet của VM") from None
    if len(raw) > MOST_BYTES:
        raise FeedError("File tải về lớn bất thường, đã bỏ")
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        raise FeedError("Trang trả về nội dung không đọc được") from None


def _day(value):
    """Ngày dạng chữ nếu đúng, ngược lại là chuỗi rỗng."""
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return ""


def _text(value, size):
    return " ".join(str(value or "").replace("\0", "").split())[:size]


def read_kev(answer):
    """Giữ lại những dòng về sản phẩm EveSystem nhận ra được, bỏ phần còn lại."""
    try:
        rows = answer["vulnerabilities"]
        kept = []
        for row in rows:
            maker, product = _text(row["vendorProject"], 100), _text(row["product"], 200)
            about = _text(row.get("shortDescription"), 600)
            text = f"{maker} {product} {about}"
            keys = [
                p.key
                for p in PRODUCTS
                if re.search(p.maker, maker, re.IGNORECASE) and re.search(p.named, text)
            ]
            if keys and CVE.fullmatch(row["cveID"]) and _day(row["dateAdded"]):
                kept.append(
                    {
                        "cve": row["cveID"],
                        "products": keys,
                        "added": _day(row["dateAdded"]),
                        "about": about,
                        "ransomware": row.get("knownRansomwareCampaignUse") == "Known",
                    }
                )
    except (KeyError, TypeError, AttributeError):
        raise FeedError("Danh sách KEV đổi cấu trúc, chưa đọc được") from None
    if not kept:
        raise FeedError("Danh sách KEV rỗng, đã bỏ")
    return kept


def read_cycles(answer):
    try:
        kept = [
            {
                "name": _text(row["name"], 40),
                "end": _day(row["eolFrom"]),
                "is_over": row["isEol"] is True,
                "latest": _text((row.get("latest") or {}).get("name"), 40),
            }
            for row in answer["result"]["releases"]
        ]
    except (KeyError, TypeError, AttributeError):
        raise FeedError("Danh sách vòng đời đổi cấu trúc, chưa đọc được") from None
    if not kept:
        raise FeedError("Danh sách vòng đời rỗng, đã bỏ")
    return kept


def _download(name):
    if name != KEV:
        return read_cycles(_get(CYCLE_URL.format(name)))
    for url in KEV_URLS[:-1]:
        try:
            return read_kev(_get(url))
        except FeedError:
            continue
    return read_kev(_get(KEV_URLS[-1]))


def fetch_next(now=None):
    """Tải tối đa một danh sách mỗi lượt, để tin cảnh báo không phải chờ lâu."""
    now = now or timezone.now()
    rows = {feed.name: feed for feed in Feed.objects.defer("data")}
    for name in NAMES:
        feed = rows.get(name) or Feed(name=name)
        if feed.fetched_at and now - feed.fetched_at < EVERY:
            continue
        if feed.tried_at and now - feed.tried_at < RETRY:
            continue
        values = {"tried_at": now}
        try:
            values |= {"data": _download(name), "fetched_at": now, "error": ""}
        except FeedError as problem:
            # Giữ bản cũ, có còn hơn không.
            values["error"] = str(problem)[:200]
        Feed.objects.update_or_create(name=name, defaults=values)
        return name
    return ""
