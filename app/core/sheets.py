"""Đọc file Excel người dùng gửi lên, tạo file mẫu để điền. Không chạy macro, công thức."""

import re
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime

import xlsxwriter
from python_calamine import CalamineError, load_workbook

from .forms import nfc

MAX_MB = 5
MAX_BYTES = MAX_MB * 1024 * 1024
MAX_ROWS = 1000
# File nén nhỏ có thể bung ra rất lớn hoặc có một ô ở tận cuối trang tính.
# Cả hai đều làm hết bộ nhớ nên phải kiểm tra trước khi giao cho thư viện đọc.
MAX_UNPACKED = 60 * 1024 * 1024
MAX_PARTS = 500
FAR_ROW = 20_000
FAR_COLUMN = 200
CELL = re.compile(rb'<(?:\w+:)?(?:c|row)\b[^>]*?\sr\s*=\s*["\']([A-Za-z]*)(\d+)["\']')


class FileProblem(Exception):
    """File không đọc được. Nội dung lỗi hiện thẳng cho người dùng."""


@dataclass
class Row:
    """Một dòng trong file sau khi kiểm tra."""

    number: int
    values: dict
    errors: list = field(default_factory=list)
    form: object = None
    updates: bool = False


def key(text):
    return " ".join(nfc(str(text)).replace("*", " ").split()).casefold()


def _column_number(letters):
    number = 0
    for char in letters.upper():
        number = number * 26 + char - 64
    return number


def _check_package(file):
    try:
        with zipfile.ZipFile(file) as package:
            parts = package.infolist()
            if len(parts) > MAX_PARTS:
                raise FileProblem("File có cấu trúc lạ, không nhận")
            total = 0
            for part in parts:
                with package.open(part) as stream:
                    # Đọc thật thay vì tin kích thước ghi trong file.
                    data = stream.read(MAX_UNPACKED - total + 1)
                total += len(data)
                if total > MAX_UNPACKED:
                    raise FileProblem("File bung ra quá lớn, không nhận")
                if part.filename.endswith((".xml", ".rels")):
                    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                        raise FileProblem("File có cấu trúc lạ, không nhận")
                    for letters, row in CELL.findall(data):
                        if int(row[:9]) > FAR_ROW or _column_number(letters[:4]) > FAR_COLUMN:
                            raise FileProblem(
                                "File có ô nằm quá xa. Chép dữ liệu sang file mẫu rồi thử lại"
                            )
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError):
        raise FileProblem("Không đọc được file. Lưu lại dạng .xlsx, không đặt mật khẩu") from None
    except zlib.error:
        raise FileProblem("File bị hỏng") from None


def text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "có" if value else "không"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime | date):
        return f"{value:%d/%m/%Y}"
    return nfc(str(value)).replace("\0", "").strip()


def read(file, columns, main, what):
    """Trả về danh sách {"so": số dòng trong Excel, tên cột: chữ}.

    columns: (khoá, tiêu đề, bắt buộc, độ rộng). main: cột dùng để nhận ra dòng tiêu đề.
    """
    if file.size > MAX_BYTES:
        raise FileProblem(f"File lớn hơn {MAX_MB} MB")
    file.seek(0)
    _check_package(file)
    file.seek(0)
    try:
        sheet = load_workbook(file).get_sheet_by_index(0)
        table = sheet.to_python(skip_empty_area=False)
    except (CalamineError, IndexError, ValueError):
        raise FileProblem("Không đọc được file. Lưu lại dạng .xlsx rồi thử lại") from None

    wanted = {key(title): name for name, title, _, _ in columns}
    for number, line in enumerate(table[:20], start=1):
        found = {}
        for i, cell in enumerate(line):
            name = wanted.get(key(cell))
            if name and name not in found:
                found[name] = i
        if main in found:
            header = number
            break
    else:
        title = next(title for name, title, _, _ in columns if name == main)
        raise FileProblem(f"Không thấy cột {title}. Dùng file mẫu để có đúng các cột")
    missing = [title for name, title, must, _ in columns if must and name not in found]
    if missing:
        raise FileProblem(f"Thiếu cột {', '.join(missing)}")

    rows = []
    for number, line in enumerate(table[header:], start=header + 1):
        values = {name: text(line[i]) for name, i in found.items()}
        if any(values.values()):
            rows.append({"so": number, **values})
        if len(rows) > MAX_ROWS:
            raise FileProblem("File có hơn 1.000 dòng. Chia thành nhiều file nhỏ")
    if not rows:
        raise FileProblem(f"File chưa có dòng {what} nào")
    return rows


def workbook_file(sheets):
    file = tempfile.TemporaryFile()  # noqa: SIM115 (FileResponse tự đóng)
    options = {
        "strings_to_formulas": False,
        "strings_to_urls": False,
        "strings_to_numbers": False,
        "in_memory": True,
    }
    with xlsxwriter.Workbook(file, options) as book:
        sheets(book)
    file.seek(0)
    return file


def input_sheet(book, name, columns):
    """Trang tính để điền, cột bắt buộc có dấu *."""
    sheet = book.add_worksheet(name)
    must = book.add_format({"bold": True, "bg_color": "#E7EFFD", "border": 1})
    may = book.add_format({"bold": True, "bg_color": "#EEF1F5", "border": 1})
    # Định dạng chữ để Excel không bỏ số 0 đầu của serial, không đổi ngày.
    text = book.add_format({"num_format": "@"})
    for i, (_, title, required, width) in enumerate(columns):
        sheet.set_column(i, i, width, text)
        sheet.write_string(0, i, f"{title} *" if required else title, must if required else may)
    sheet.freeze_panes(1, 1)
    return sheet


def error_rows(sheet, rows, columns):
    """Ghi các dòng lỗi kèm cách sửa vào cột cuối."""
    for i, row in enumerate((r for r in rows if r.errors), start=1):
        for col, (name, *_) in enumerate(columns):
            sheet.write_string(i, col, row.values.get(name, ""))
        fix = "; ".join(f"{column}: {message}" for column, _, message in row.errors)
        sheet.write_string(i, len(columns), fix)
