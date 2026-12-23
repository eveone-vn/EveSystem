"""Phần chung khi xuất Excel."""

import tempfile
from contextlib import contextmanager
from datetime import date, datetime

import xlsxwriter
from django.utils import timezone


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
                sheet.write_string(row, col, str(value))
    return sheet
