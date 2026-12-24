"""Nhập, xuất danh sách IP bằng Excel. File xuất ra sửa rồi nhập lại được."""

import ipaddress
import tempfile

from core import sheets
from core.sheets import Row, key, workbook_file
from core.xlsx import add_table, workbook
from inventory.models import Device, Site

from .forms import AddressForm
from .models import IpAddress, Subnet

COLUMNS = [
    ("site", "Địa điểm", True, 20),
    ("address", "Địa chỉ IP", True, 18),
    ("device", "Thiết bị", False, 24),
    ("name", "Dùng cho", False, 28),
    ("state", "Trạng thái", False, 14),
    ("note", "Ghi chú", False, 36),
]
TITLES = {name: title for name, title, _, _ in COLUMNS}


def read(file):
    return sheets.read(file, COLUMNS, "address", "IP")


def check(raw_rows, update=False):
    sites = {key(s.name): s for s in Site.objects.all()}
    devices = {key(d.name): d for d in Device.objects.filter(is_active=True)}
    states = {key(label): value for value, label in IpAddress.State.choices}
    subnets = {}
    for subnet in Subnet.objects.select_related("site", "vlan"):
        subnets.setdefault(subnet.site_id, []).append(subnet)
    existing = {
        (row.subnet_id, row.address): row for row in IpAddress.objects.select_related("device")
    }
    seen, rows = {}, []
    for raw in raw_rows:
        values = {k: v for k, v in raw.items() if k != "so"}
        row = Row(raw["so"], values)
        rows.append(row)
        wrong = _check_row(row, values, sites, devices, states, subnets, existing, seen, update)
        if wrong:
            column, message = wrong
            row.errors.append((TITLES[column], values.get(column, ""), message))
    return rows


def _check_row(row, values, sites, devices, states, subnets, existing, seen, update):
    """Trả về (cột, cách sửa) của lỗi đầu tiên."""
    site = sites.get(key(values.get("site", "")))
    if site is None:
        return "site", "Chưa có địa điểm này. Thêm địa điểm trước hoặc sửa tên cho khớp"
    try:
        address = ipaddress.ip_address(values.get("address", ""))
    except ValueError:
        return "address", "Không phải địa chỉ IP"
    subnet = next((s for s in subnets.get(site.pk, ()) if address in s.network), None)
    if subnet is None:
        return "address", f"{site} chưa khai báo dải IP chứa địa chỉ này"
    spot = (subnet.pk, str(address))
    if spot in seen:
        return "address", f"Trùng IP với dòng {seen[spot]}"
    seen[spot] = row.number
    data = {"address": str(address), "state": IpAddress.State.USED, "name": "", "note": ""}
    old = existing.get(spot)
    if old and update:
        if old.is_mgmt:
            return "address", f"IP quản trị của {old.device}, sửa ở trang thiết bị"
        row.updates = True
        data |= {"state": old.state, "name": old.name, "note": old.note, "device": old.device_id}
    elif old:
        owner = old.owner or old.get_state_display().lower()
        return "address", f"IP đang gắn với {owner}. Đổi IP hoặc chọn cập nhật IP đã có"
    data |= {name: values[name] for name in ("name", "note") if values.get(name)}
    if values.get("state"):
        if key(values["state"]) not in states:
            return "state", f"Trạng thái phải là: {', '.join(IpAddress.State.labels)}"
        data["state"] = states[key(values["state"])]
    if values.get("device"):
        device = devices.get(key(values["device"]))
        if device is None or device.site_id != site.pk:
            return "device", "Địa điểm này không có thiết bị đang dùng nào tên như vậy"
        data["device"] = device.pk
    data["device"] = data.get("device") or ""
    row.form = AddressForm(data, instance=old if row.updates else None, subnet=subnet)
    for column, messages in row.form.errors.items():
        return column if column in TITLES else "address", messages[0]
    return None


def template_file():
    def build(book):
        sheets.input_sheet(book, "Địa chỉ IP", COLUMNS)
        guide = book.add_worksheet("Hướng dẫn")
        guide.set_column(0, 0, 100)
        lines = [
            "Mỗi dòng ở trang Địa chỉ IP là một IP đang dùng hoặc giữ chỗ.",
            "Dải IP phải khai báo trong EveSystem trước, IP tự vào đúng dải.",
            "Ghi Thiết bị khi máy đã có trong danh mục, còn lại ghi ở cột Dùng cho.",
            f"Trạng thái: {', '.join(IpAddress.State.labels)}. Để trống là Đang dùng.",
            "IP quản trị của thiết bị tự có, không cần nhập ở đây.",
            "",
            "Dải IP đang có:",
            *(f"{s.site}: {s.network} {s.title}" for s in Subnet.objects.select_related("site")),
        ]
        for i, line in enumerate(lines):
            guide.write_string(i, 0, line)

    return workbook_file(build)


def errors_file(rows):
    def build(book):
        columns = [*COLUMNS, ("", "Cách sửa", False, 80)]
        sheets.error_rows(sheets.input_sheet(book, "Địa chỉ IP", columns), rows, COLUMNS)

    return workbook_file(build)


def export_file(addresses, subnets):
    file = tempfile.TemporaryFile()  # noqa: SIM115 (FileResponse tự đóng)
    with workbook(file) as book:
        add_table(
            book,
            "Địa chỉ IP",
            [(title, width) for _, title, _, width in COLUMNS]
            + [("Dải IP", 20), ("IP quản trị", 12)],
            (
                (
                    row.subnet.site.name,
                    row.address,
                    row.device.name if row.device else "",
                    row.name,
                    row.get_state_display(),
                    row.note,
                    str(row.subnet),
                    "có" if row.is_mgmt else "",
                )
                for row in addresses
            ),
        )
        add_table(
            book,
            "Dải IP",
            [
                ("Địa điểm", 20),
                ("Dải IP", 20),
                ("Dùng cho", 24),
                ("VLAN", 8),
                ("Tên VLAN", 24),
                ("Gateway", 18),
                ("DHCP từ", 18),
                ("DHCP tới", 18),
                ("Ghi chú", 36),
            ],
            (
                (
                    s.site.name,
                    str(s.network),
                    s.name,
                    s.vlan.number if s.vlan else "",
                    s.vlan.name if s.vlan else "",
                    s.gateway,
                    s.dhcp_from,
                    s.dhcp_to,
                    s.note,
                )
                for s in subnets
            ),
        )
    file.seek(0)
    return file
