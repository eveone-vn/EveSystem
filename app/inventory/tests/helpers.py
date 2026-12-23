from io import BytesIO

import xlsxwriter
from django.core.files.uploadedfile import SimpleUploadedFile

from inventory.excel import COLUMNS

HEADERS = [title for _, title, _, _ in COLUMNS]


def xlsx(rows, headers=HEADERS):
    """rows: danh sách dict theo tên cột tiếng Việt, hoặc danh sách ô."""
    buffer = BytesIO()
    with xlsxwriter.Workbook(buffer) as book:
        sheet = book.add_worksheet()
        day = book.add_format({"num_format": "dd/mm/yyyy"})
        for col, title in enumerate(headers):
            sheet.write(0, col, title)
        for i, row in enumerate(rows, start=1):
            for col, title in enumerate(headers):
                value = row.get(title)
                if hasattr(value, "year"):
                    sheet.write_datetime(i, col, value, day)
                elif value is not None:
                    sheet.write(i, col, value)
    return buffer.getvalue()


def upload(content, name="thiet-bi.xlsx"):
    return SimpleUploadedFile(name, content)


def line(name, **extra):
    return {"Tên thiết bị": name, "Loại": "Switch", "Địa điểm": "Trụ sở"} | extra
