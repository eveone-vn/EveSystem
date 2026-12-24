"""Đọc, kiểm tra file Excel danh sách thiết bị. Không chạy macro, không chạy công thức."""

import re
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime

import xlsxwriter
from python_calamine import CalamineError, load_workbook

from core.forms import nfc

from .forms import MAX_MB, DeviceForm
from .models import Device, Rack, Site

MAX_BYTES = MAX_MB * 1024 * 1024
MAX_ROWS = 1000
# File nén nhỏ có thể bung ra rất lớn hoặc có một ô ở tận cuối trang tính.
# Cả hai đều làm hết bộ nhớ nên phải kiểm tra trước khi giao cho thư viện đọc.
MAX_UNPACKED = 60 * 1024 * 1024
MAX_PARTS = 500
FAR_ROW = 20_000
FAR_COLUMN = 200
CELL = re.compile(rb'<(?:\w+:)?(?:c|row)\b[^>]*?\sr\s*=\s*["\']([A-Za-z]*)(\d+)["\']')

COLUMNS = [
    ("name", "Tên thiết bị", True, 24),
    ("asset_code", "Mã tài sản", False, 14),
    ("kind", "Loại", True, 16),
    ("site", "Địa điểm", True, 20),
    ("rack", "Tủ rack", False, 16),
    ("rack_unit", "Vị trí U", False, 10),
    ("rack_height", "Số U chiếm", False, 12),
    ("place", "Vị trí đặt", False, 24),
    ("holder", "Người giữ", False, 20),
    ("vendor", "Hãng", False, 16),
    ("model", "Model", False, 20),
    ("serial", "Serial", False, 22),
    ("firmware", "Firmware", False, 14),
    ("mgmt_ip", "IP quản trị", False, 18),
    ("mgmt_url", "Trang quản trị", False, 30),
    ("warranty_until", "Bảo hành tới", False, 16),
    ("note", "Ghi chú", False, 36),
]
TITLES = {key: title for key, title, _, _ in COLUMNS}
KIND_ALIASES = {
    "firewall": "firewall",
    "wifi": "wifi",
    "access point": "wifi",
    "ap": "wifi",
    "server": "server",
    "nas": "storage",
    "ups": "ups",
    "printer": "printer",
}


class FileProblem(Exception):
    """File không đọc được. Nội dung lỗi hiện thẳng cho người dùng."""


@dataclass
class Row:
    number: int
    values: dict
    errors: list = field(default_factory=list)
    form: DeviceForm | None = None
    updates: bool = False


def _key(text):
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


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "có" if value else "không"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime | date):
        return f"{value:%d/%m/%Y}"
    return nfc(str(value)).replace("\0", "").strip()


def read(file):
    """Trả về danh sách {"so": số dòng trong Excel, tên cột: chữ}."""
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

    wanted = {_key(title): key for key, title, _, _ in COLUMNS}
    for number, line in enumerate(table[:20], start=1):
        found = {}
        for i, cell in enumerate(line):
            key = wanted.get(_key(cell))
            if key and key not in found:
                found[key] = i
        if "name" in found:
            header = number
            break
    else:
        raise FileProblem("Không thấy cột Tên thiết bị. Dùng file mẫu để có đúng các cột")
    missing = [title for key, title, must, _ in COLUMNS if must and key not in found]
    if missing:
        raise FileProblem(f"Thiếu cột {', '.join(missing)}")

    rows = []
    for number, line in enumerate(table[header:], start=header + 1):
        values = {key: _text(line[i]) for key, i in found.items()}
        if any(values.values()):
            rows.append({"so": number, **values})
        if len(rows) > MAX_ROWS:
            raise FileProblem("File có hơn 1.000 dòng. Chia thành nhiều file nhỏ")
    if not rows:
        raise FileProblem("File chưa có dòng thiết bị nào")
    return rows


def check(raw_rows, update=False):
    """Kiểm tra từng dòng bằng đúng quy tắc của màn hình thêm thiết bị."""
    kinds = {_key(label): value for value, label in Device.Kind.choices} | KIND_ALIASES
    sites = {_key(s.name): s for s in Site.objects.all()}
    existing = {_key(d.name): d for d in Device.objects.select_related("site")}
    racks = {(r.site_id, _key(r.name)): r for r in Rack.objects.all()}
    seen, codes, units = {}, {}, {}
    rows = []
    for raw in raw_rows:
        values = {k: v for k, v in raw.items() if k != "so"}
        row = Row(raw["so"], values)
        rows.append(row)
        name = _key(values.get("name", ""))
        site = sites.get(_key(values.get("site", "")))
        kind = kinds.get(_key(values.get("kind", "")), values.get("kind", ""))
        old = existing.get(name)
        data = dict(values)
        if old and update:
            row.updates = True
            # Cột không có trong file, ô để trống thì giữ thông tin cũ.
            kept = DeviceForm(instance=old).initial
            data = {k: ("" if v is None else str(v)) for k, v in kept.items()}
            data |= {k: v for k, v in values.items() if v}
        data |= {"site": site.pk if site else "", "kind": kind}
        if site and not values.get("site"):
            data["site"] = ""
        if values.get("rack"):
            rack = racks.get((site.pk if site else None, _key(values["rack"])))
            data["rack"] = rack.pk if rack else "0"
        row.form = DeviceForm(data, instance=old if old and update else None)
        if row.updates and old.parent_id and site != old.site:
            message = f"Module này gắn vào {old.parent}, muốn đổi địa điểm thì chuyển thiết bị đó"
            row.errors.append((TITLES["site"], values["site"], message))
        for key, messages in row.form.errors.items():
            message = messages[0]
            if key == "site" and values.get("site"):
                message = "Chưa có địa điểm này. Thêm địa điểm trước hoặc sửa tên cho khớp"
            elif key == "kind" and values.get("kind"):
                message = f"Loại phải là một trong: {', '.join(Device.Kind.labels)}"
            elif key == "rack" and data["rack"] == "0":
                message = "Địa điểm này chưa có tủ đó. Thêm tủ trước hoặc sửa tên cho khớp"
            elif key == "name" and old:
                message = "Tên đã có. Đổi tên hoặc chọn cập nhật thiết bị cũ"
            row.errors.append((TITLES.get(key, ""), values.get(key, ""), message))
        if name and name in seen:
            message = f"Trùng tên với dòng {seen[name]}"
            row.errors.append((TITLES["name"], values["name"], message))
        elif name:
            seen[name] = row.number
        if not row.errors:
            _check_same_file(row, codes, units)
    return rows


def _check_same_file(row, codes, units):
    """Hai dòng trong cùng một file giành nhau một mã tài sản hoặc một chỗ trong tủ."""
    data = row.form.cleaned_data
    code = data["asset_code"]
    if code and codes.setdefault(code, row.number) != row.number:
        message = f"Trùng mã tài sản với dòng {codes[code]}"
        row.errors.append((TITLES["asset_code"], code, message))
        return
    if not data.get("rack") or not data.get("rack_unit") or not row.form.instance.is_active:
        return
    mine = [(data["rack"].pk, data["rack_unit"] + i) for i in range(data["rack_height"])]
    taken = next((spot for spot in mine if spot in units), None)
    if taken:
        message = f"U{taken[1]} đã xếp cho dòng {units[taken]}"
        row.errors.append((TITLES["rack_unit"], str(data["rack_unit"]), message))
    else:
        units.update(dict.fromkeys(mine, row.number))


def _workbook(sheets):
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


def _device_sheet(book, extra=()):
    sheet = book.add_worksheet("Thiết bị")
    must = book.add_format({"bold": True, "bg_color": "#E7EFFD", "border": 1})
    may = book.add_format({"bold": True, "bg_color": "#EEF1F5", "border": 1})
    # Định dạng chữ để Excel không bỏ số 0 đầu của serial, không đổi ngày.
    text = book.add_format({"num_format": "@"})
    columns = [*COLUMNS, *extra]
    for i, (_, title, required, width) in enumerate(columns):
        sheet.set_column(i, i, width, text)
        sheet.write_string(0, i, f"{title} *" if required else title, must if required else may)
    sheet.freeze_panes(1, 1)
    return sheet


def template_file():
    def build(book):
        sheet = _device_sheet(book)
        sheet.data_validation(
            1,
            1,
            MAX_ROWS,
            1,
            {
                "validate": "list",
                "source": Device.Kind.labels,
                "error_title": "Loại chưa đúng",
                "error_message": "Chọn một loại trong danh sách",
            },
        )
        guide = book.add_worksheet("Hướng dẫn")
        guide.set_column(0, 0, 100)
        lines = [
            "Mỗi dòng ở trang Thiết bị là một thiết bị. Cột có dấu * là bắt buộc.",
            "Loại: chọn trong danh sách có sẵn ở từng ô.",
            "Địa điểm: gõ đúng tên đã khai báo trong EveSystem.",
            "Tủ rack: gõ đúng tên tủ đã khai báo ở địa điểm đó. Vị trí U là vạch dưới cùng.",
            "Mã tài sản: để trống thì EveSystem tự đặt.",
            "Bảo hành tới: dạng ngày/tháng/năm, ví dụ 31/12/2027.",
            "Không ghi mật khẩu thiết bị vào file này.",
            "",
            "Địa điểm đang có:",
            *Site.objects.values_list("name", flat=True),
        ]
        for i, line in enumerate(lines):
            guide.write_string(i, 0, line)

    return _workbook(build)


def errors_file(rows):
    def build(book):
        sheet = _device_sheet(book, [("", "Cách sửa", False, 80)])
        for i, row in enumerate((r for r in rows if r.errors), start=1):
            for col, (key, *_) in enumerate(COLUMNS):
                sheet.write_string(i, col, row.values.get(key, ""))
            fix = "; ".join(f"{column}: {message}" for column, _, message in row.errors)
            sheet.write_string(i, len(COLUMNS), fix)

    return _workbook(build)
