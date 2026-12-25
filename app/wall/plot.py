"""Vẽ đường biểu đồ thành SVG ngay trên máy chủ, đúng cỡ khối trên khung 1920 x 1080."""

import math
import time
from datetime import UTC, datetime

from django.utils import timezone

LEFT, RIGHT, TOP, BOTTOM = 58, 6, 10, 26
SIZES = (1, 2, 2.5, 5, 10)


def round_up(value):
    """Mốc cao nhất của trục đứng, là số tròn dễ đọc: 1, 2, 2,5, 5, 10, 20..."""
    if value <= 0:
        return 1
    base = 10 ** math.floor(math.log10(value))
    return next(base * size for size in SIZES if base * size >= value * 0.999)


def _label(value):
    return f"{value:g}".replace(".", ",")


def draw(lines, start, end, step, width, height):
    """lines: [{thời điểm: giá trị}]. Lúc không có số liệu thì đường đứt, không nối liền."""
    top = round_up(max((v for row in lines for v in row.values() if math.isfinite(v)), default=0))
    across, down = width - LEFT - RIGHT, height - TOP - BOTTOM
    base = TOP + down

    def x_of(moment):
        return LEFT + across * (moment - start) / (end - start)

    def y_of(value):
        return base - down * min(max(value, 0), top) / top

    drawn = []
    for row in lines:
        path, area, run = [], [], []
        for moment in [*range(start, end + 1, step), None]:
            value = row.get(moment) if moment is not None else None
            if value is not None and math.isfinite(value):
                run.append((x_of(moment), y_of(value)))
                continue
            if len(run) > 1:
                line = "L".join(f"{x:.1f} {y:.1f}" for x, y in run)
                path.append(f"M{line}")
                area.append(f"M{line}L{run[-1][0]:.1f} {base}L{run[0][0]:.1f} {base}Z")
            run = []
        drawn.append({"path": "".join(path), "area": "".join(area)})
    marks = [
        {"y": round(y_of(top * part / 2), 1), "text": _label(top * part / 2)} for part in (0, 1, 2)
    ]
    every = next(size for size in (900, 1800, 3600, 7200, 14400) if (end - start) / size <= 7)
    # Mốc giờ tròn theo giờ Việt Nam.
    offset = int(timezone.localtime().utcoffset().total_seconds())
    first = -(-(start + offset) // every) * every - offset
    hours = []
    for moment in range(first, end + 1, every):
        x = x_of(moment)
        if LEFT + 20 <= x <= width - 28:
            local = timezone.localtime(datetime.fromtimestamp(moment, tz=UTC))
            hours.append({"x": round(x, 1), "text": f"{local:%H:%M}"})
    return {
        "width": width,
        "height": height,
        "left": LEFT,
        "right": width - RIGHT,
        "bottom": base,
        "lines": drawn,
        "marks": marks,
        "hours": hours,
        "is_empty": not any(row["path"] for row in drawn),
    }


def window(seconds, step, now=None):
    end = int(now or time.time()) // step * step
    return end - seconds, end
