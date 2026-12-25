from urllib.parse import urlencode

from django import template
from django.urls import reverse
from django.utils.formats import number_format

from monitor.charts import DAY, readable, scale_of

register = template.Library()


def _number(value, digits=1):
    """2,0 viết thành 2, 2,5 giữ nguyên."""
    # number_format chỉ cắt bớt số lẻ, không làm tròn.
    text = number_format(round(value, digits), digits, force_grouping=True)
    return text.rstrip("0").rstrip(",") if "," in text else text


@register.filter
def bps(value):
    if value is None:
        return ""
    divide, unit = scale_of(value)
    return f"{_number(value / divide)} {unit}"


@register.filter
def dung_luong(value):
    """Dung lượng theo cách Windows, NAS hiển thị: 1 GB là 1024 MB."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{_number(value)} {unit}"
        value /= 1024


@register.filter
def khoang(seconds):
    """11 ngày 9 giờ, 3 giờ 5 phút, 40 giây."""
    seconds = int(seconds)
    names = ((86400, "ngày"), (3600, "giờ"), (60, "phút"), (1, "giây"))
    for index, (size, name) in enumerate(names):
        if seconds >= size:
            text = f"{seconds // size} {name}"
            if index < 2 and (rest := seconds % size // names[index + 1][0]):
                text += f" {rest} {names[index + 1][1]}"
            return text
    return "0 giây"


@register.filter
def phut(minutes):
    return khoang(minutes * 60)


@register.filter
def so(value, digits=1):
    return _number(value, digits)


@register.filter
def phan_tram(value):
    """Làm tròn xuống để 99,96% không thành 100%."""
    return _number(int(value * 10) / 10)


register.filter("ten_muc", readable)


@register.simple_tag
def bieu_do(device, chart, item="", period=DAY):
    """Địa chỉ lấy số liệu của một biểu đồ."""
    query = {"khoang": period.key} | ({"muc": item} if item else {})
    return f"{reverse('bieu-do', args=[device.pk, chart.key])}?{urlencode(query)}"


@register.filter
def duong_nho(values):
    """Các đoạn đường gấp khúc trong khung 96 x 28, thang 0 tới 100. Giờ thiếu số liệu để trống."""
    parts, run = [], []
    for index, value in enumerate(values):
        if value is None:
            parts.append(run)
            run = []
        else:
            spot = 27 - min(max(value, 0), 100) * 0.26
            run.append(f"{index * 96 / max(len(values) - 1, 1):.1f},{spot:.1f}")
    return [" ".join(run) for run in [*parts, run] if len(run) > 1]
