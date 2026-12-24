"""Kiểm tra file Excel danh sách thiết bị, tạo file mẫu."""

from core import sheets
from core.sheets import MAX_ROWS, Row, key, workbook_file
from ipam.rules import subnet_of

from .forms import DeviceForm
from .models import Device, Rack, Site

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


def read(file):
    return sheets.read(file, COLUMNS, "name", "thiết bị")


def check(raw_rows, user, update=False):
    """Kiểm tra từng dòng bằng đúng quy tắc của màn hình thêm thiết bị."""
    kinds = {key(label): value for value, label in Device.Kind.choices} | KIND_ALIASES
    sites = {key(s.name): s for s in Site.objects.all()}
    existing = {key(d.name): d for d in Device.objects.select_related("site")}
    racks = {(r.site_id, key(r.name)): r for r in Rack.objects.all()}
    seen, codes, units, ips = {}, {}, {}, {}
    rows = []
    for raw in raw_rows:
        values = {k: v for k, v in raw.items() if k != "so"}
        row = Row(raw["so"], values)
        rows.append(row)
        name = key(values.get("name", ""))
        site = sites.get(key(values.get("site", "")))
        kind = kinds.get(key(values.get("kind", "")), values.get("kind", ""))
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
            rack = racks.get((site.pk if site else None, key(values["rack"])))
            data["rack"] = rack.pk if rack else "0"
        row.form = DeviceForm(data, instance=old if old and update else None, user=user)
        if row.updates and old.parent_id and site != old.site:
            message = f"Module này gắn vào {old.parent}, muốn đổi địa điểm thì chuyển thiết bị đó"
            row.errors.append((TITLES["site"], values["site"], message))
        for column, messages in row.form.errors.items():
            message = messages[0]
            if column == "site" and values.get("site"):
                message = "Chưa có địa điểm này. Thêm địa điểm trước hoặc sửa tên cho khớp"
            elif column == "kind" and values.get("kind"):
                message = f"Loại phải là một trong: {', '.join(Device.Kind.labels)}"
            elif column == "rack" and data["rack"] == "0":
                message = "Địa điểm này chưa có tủ đó. Thêm tủ trước hoặc sửa tên cho khớp"
            elif column == "name" and old:
                message = "Tên đã có. Đổi tên hoặc chọn cập nhật thiết bị cũ"
            row.errors.append((TITLES.get(column, ""), values.get(column, ""), message))
        if name and name in seen:
            message = f"Trùng tên với dòng {seen[name]}"
            row.errors.append((TITLES["name"], values["name"], message))
        elif name:
            seen[name] = row.number
        if not row.errors:
            _check_same_file(row, codes, units, ips)
    return rows


def _check_same_file(row, codes, units, ips):
    """Hai dòng trong cùng một file giành nhau một mã tài sản, một IP, một chỗ trong tủ."""
    data = row.form.cleaned_data
    device = row.form.instance
    code = data["asset_code"]
    if code and codes.setdefault(code, row.number) != row.number:
        message = f"Trùng mã tài sản với dòng {codes[code]}"
        row.errors.append((TITLES["asset_code"], code, message))
        return
    if not device.is_active:
        return
    if data["mgmt_ip"] and (subnet := subnet_of(device.site_id, data["mgmt_ip"])):
        spot = (subnet.pk, data["mgmt_ip"])
        if ips.setdefault(spot, row.number) != row.number:
            message = f"Trùng IP với dòng {ips[spot]}"
            row.errors.append((TITLES["mgmt_ip"], data["mgmt_ip"], message))
            return
    if not data.get("rack") or not data.get("rack_unit"):
        return
    mine = [(data["rack"].pk, data["rack_unit"] + i) for i in range(data["rack_height"])]
    taken = next((spot for spot in mine if spot in units), None)
    if taken:
        message = f"U{taken[1]} đã xếp cho dòng {units[taken]}"
        row.errors.append((TITLES["rack_unit"], str(data["rack_unit"]), message))
    else:
        units.update(dict.fromkeys(mine, row.number))


def template_file():
    def build(book):
        sheet = sheets.input_sheet(book, "Thiết bị", COLUMNS)
        kind = list(TITLES).index("kind")
        sheet.data_validation(
            1,
            kind,
            MAX_ROWS,
            kind,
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

    return workbook_file(build)


def errors_file(rows):
    def build(book):
        columns = [*COLUMNS, ("", "Cách sửa", False, 80)]
        sheets.error_rows(sheets.input_sheet(book, "Thiết bị", columns), rows, COLUMNS)

    return workbook_file(build)
