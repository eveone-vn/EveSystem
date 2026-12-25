"""Biểu đồ số dòng nhật ký theo thời gian, bấm một cột để xem riêng khoảng đó."""

from datetime import timedelta

from django.utils import timezone

from . import store

MOST_BARS = 60
STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440)
SHIFT = timedelta(hours=7)


def step_of(start, end):
    """Khoảng nhỏ nhất, tính bằng phút, mà số cột vẫn vừa một hàng."""
    minutes = (end - start) / timedelta(minutes=1)
    return next((step for step in STEPS if minutes / step <= MOST_BARS), None)


def _floor(moment, step):
    seconds = step * 60
    return moment - timedelta(seconds=(moment + SHIFT).timestamp() % seconds)


def _name(step):
    if step < 60:
        return f"{step} phút"
    return f"{step // 60} giờ" if step < 1440 else "ngày"


def _link(params, start, end):
    params = params.copy()
    for name in ("truoc", "khoang", "tu", "den"):
        params.pop(name, None)
    params["khoang"] = "chon"
    params["tu"] = f"{timezone.localtime(start):%Y-%m-%dT%H:%M}"
    params["den"] = f"{timezone.localtime(end):%Y-%m-%dT%H:%M}"
    return params.urlencode()


def draw(look, start, end, params):
    """None khi khoảng quá dài hoặc không có dòng nào."""
    step = step_of(start, end)
    found = store.over_time(look, step) if step else {}
    if not found:
        return None
    width = timedelta(minutes=step)
    first, bars, top = _floor(start, step), [], max(total for total, _ in found.values())
    for index in range(int((end - first) / width) + 1):
        at = first + index * width
        if at >= end:
            break
        total, bad = found.get(at, (0, 0))
        # Có một dòng cũng phải nhìn thấy cột.
        tall = max(round(total * 100 / top), 3) if total else 0
        red = min(max(round(bad * 100 / top), 3), tall) if bad else 0
        bars.append(
            {
                "at": at,
                "x": index * 10 + 1,
                "hit": index * 10,
                "total": total,
                "bad": bad,
                "tall": tall - red,
                "tall_y": 100 - tall,
                "red": red,
                "red_y": 100 - red,
                "link": _link(params, at, at + width) if total and step > 1 else "",
            }
        )
    return {
        "bars": bars,
        "width": len(bars) * 10,
        "top": top,
        "step": _name(step),
        "total": sum(total for total, _ in found.values()),
        "bad": sum(bad for _, bad in found.values()),
        "start": first,
        "end": end,
    }
