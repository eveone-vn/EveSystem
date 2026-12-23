"""Phần chung khi xuất Excel."""

import tempfile
from contextlib import contextmanager
from datetime import date, datetime

import xlsxwriter
from django.utils import timezone

# Excel đếm theo mã UTF-16, chữ vượt giới hạn làm Excel báo file hỏng.
MAX_CELL = 32_767
CUT = "\n[Đã cắt bớt vì mỗi ô Excel chỉ chứa 32.767 ký tự. Xem đủ trên EveSystem.]"


def fit(text):
    raw = text.encode("utf-16-le")
    if len(raw) <= MAX_CELL * 2:
        return text
    return raw[: (MAX_CELL - len(CUT)) * 2].decode("utf-16-le", "ignore") + CUT


@contextmanager
def workbook(file):
    # Tắt mọi kiểu tự chuyển đổi để chữ bắt đầu bằng dấu = không thành công thức.
    options = {
        "constant_memory": True,
        "strings_to_formulas": False,
        "strings_to_urls": False,
        "strings_to_numbers": False,
        "tmpdir": tempfile.gettempdir(),
        "default_date_format": "dd/mm/yyyy",
    }
    with xlsxwriter.Workbook(file, options) as book:
        yield book


def add_table(book, name, columns, rows):
    """Một trang tính. columns: tiêu đề kèm độ rộng. Số, ngày giữ đúng kiểu, còn lại là chữ."""
    sheet = book.add_worksheet(name)
    bold = book.add_format({"bold": True})
    moment = book.add_format({"num_format": "dd/mm/yyyy hh:mm:ss"})
    for col, (title, width) in enumerate(columns):
        sheet.set_column(col, col, width)
        sheet.write_string(0, col, title, bold)
    sheet.freeze_panes(1, 0)
    for row, values in enumerate(rows, start=1):
        for col, value in enumerate(values):
            if isinstance(value, datetime):
                local = timezone.localtime(value).replace(tzinfo=None)
                sheet.write_datetime(row, col, local, moment)
            elif isinstance(value, date):
                sheet.write_datetime(row, col, value)
            elif isinstance(value, int):
                sheet.write_number(row, col, value)
            elif value:
                sheet.write_string(row, col, fit(str(value)))
    return sheet
