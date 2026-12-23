"""Tính ngày tới hạn của kế hoạch định kỳ.

Mọi lần đều tính từ ngày gốc. Nhờ vậy kế hoạch ngày 31 rơi vào 28/02 rồi vẫn về lại 31/03,
không bị trôi dần sang ngày 28.
"""

from calendar import monthrange
from datetime import date, timedelta

MONTHS = {"month": 1, "quarter": 3, "year": 12}
WEEKDAYS = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ Nhật"]


def occurrence(anchor, cycle, number):
    """Lần thứ number, lần đầu là 0."""
    if cycle == "week":
        return anchor + timedelta(weeks=number)
    months = anchor.month - 1 + MONTHS[cycle] * number
    year, month = anchor.year + months // 12, months % 12 + 1
    return date(year, month, min(anchor.day, monthrange(year, month)[1]))


def next_after(anchor, cycle, day):
    """Lần gần nhất nằm sau day."""
    if day < anchor:
        return anchor
    if cycle == "week":
        number = (day - anchor).days // 7
    else:
        number = ((day.year - anchor.year) * 12 + day.month - anchor.month) // MONTHS[cycle]
    while occurrence(anchor, cycle, number) <= day:
        number += 1
    return occurrence(anchor, cycle, number)


def describe(anchor, cycle):
    if cycle == "week":
        return f"Mỗi tuần, {WEEKDAYS[anchor.weekday()]}"
    if cycle == "year":
        return f"Mỗi năm, ngày {anchor:%d/%m}"
    name = "tháng" if cycle == "month" else "quý"
    tail = " hoặc ngày cuối tháng" if anchor.day > 28 else ""
    return f"Mỗi {name}, ngày {anchor:%d}{tail}"
