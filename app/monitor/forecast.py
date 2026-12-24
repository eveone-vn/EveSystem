"""Ước tính ngày đầy của ổ đĩa, datastore, volume.

Lấy mức dùng mỗi ngày trong 28 ngày qua, tính tốc độ tăng giữa từng cặp ngày rồi lấy số ở
giữa. Một lần chép dữ liệu lớn hay dọn ổ đĩa vì vậy không làm lệch kết quả.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from itertools import combinations
from statistics import median

from django.utils import timezone

from .prometheus import query_range

DAY = 86400
WINDOW = 28
ENOUGH = 7
# Xa hơn thì con số không còn đáng tin, chỉ nói là chưa thấy nguy cơ.
FAR = 365


@dataclass(frozen=True)
class Forecast:
    """days: còn bao nhiêu ngày thì đầy, None là chưa thấy nguy cơ trong một năm tới."""

    is_enough: bool
    days: int | None = None

    @property
    def day(self) -> date | None:
        return self.days and timezone.localdate() + timedelta(days=self.days)

    @property
    def text(self):
        if not self.is_enough:
            return f"Chưa đủ {ENOUGH} ngày số liệu để dự báo"
        if self.day:
            return f"Dự báo đầy ngày {self.day:%d/%m/%Y}"
        return "Chưa thấy nguy cơ đầy trong một năm tới"


def guess(points):
    """points: {thời điểm: phần trăm}, mỗi ngày một điểm."""
    rows = sorted(points.items())
    if not rows or rows[-1][0] - rows[0][0] < ENOUGH * DAY:
        return Forecast(is_enough=False)
    speed = median((b - a) / (end - start) for (start, a), (end, b) in combinations(rows, 2))
    left = 100 - rows[-1][1]
    if speed <= 0 or left / speed > FAR * DAY:
        return Forecast(is_enough=True)
    return Forecast(is_enough=True, days=max(1, int(left / speed / DAY)))


def of_devices(device_ids=None, now=None):
    """{mã thiết bị: {tên ổ đĩa: dự báo}}. Không chỉ rõ thiết bị thì tính tất cả."""
    chosen = ""
    if device_ids is not None:
        chosen = f'{{device=~"{"|".join(str(int(key)) for key in device_ids)}"}}'
    end = int((now or timezone.now()).timestamp())
    # Lấy số cuối trong từng ngày để ngày nào máy tắt một lúc vẫn có số liệu.
    expression = f"last_over_time(eve:disk:percent{chosen}[1d])"
    found = {}
    for labels, points in query_range(expression, end - WINDOW * DAY, end, DAY):
        found.setdefault(int(labels["device"]), {})[labels["disk"]] = guess(points)
    return found
