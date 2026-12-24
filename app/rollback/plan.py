"""Được hoàn tác, khôi phục hay không, vì sao không. Trang web, bộ chạy lệnh cùng hỏi ở đây."""

from configs.devices import Platform as Seen
from connect.models import DeviceAccount
from playbooks.rules import Platform
from runs import plan as runs_plan

from . import reverse
from .models import Rollback

Purpose = DeviceAccount.Purpose


def _device_refusal(device, *, verify=False, vendor=""):
    """Thiết bị này có nhận lệnh thay đổi từ EveSystem được không."""
    accounts = {account.purpose: account for account in device.accounts.all()}
    admin = accounts.get(Purpose.ADMIN)
    if not device.is_active or not device.mgmt_ip:
        return "Thiết bị đã ngừng dùng hoặc chưa có IP quản trị"
    if not (accounts.get(Purpose.BACKUP) or accounts.get(Purpose.READ)):
        return "Chưa có tài khoản Backup nên không lấy được bản trước khi làm"
    if admin is None or admin.protocol != DeviceAccount.Protocol.SSH:
        return "Chưa có tài khoản Quản trị vào bằng SSH"
    if admin.kind == DeviceAccount.Kind.ASK:
        return "Tài khoản Quản trị chưa lưu mật khẩu"
    if vendor == "":
        return "Loại thiết bị này chưa hỗ trợ"
    if problem := runs_plan.change_refusal(vendor, verify=verify):
        return problem
    if device.rollbacks.live().exists() and not verify:
        return "Thiết bị này đang có một lần hoàn tác, khôi phục chưa xong"
    return ""


def undo_refusal(entry, *, verify=False):
    """Chỉ hoàn tác được lần sửa mới nhất, nếu không sẽ xoá luôn việc của người sửa sau."""
    before, after = entry.before, entry.after
    if before is None or after is None:
        return "Lần này không đủ bản trước, bản sau"
    if before == after or before.digest == after.digest:
        return "File cấu hình trước, sau giống nhau nên không biết phải hoàn tác gì"
    if entry.device.configs.first() != after:
        return "Sau lần này thiết bị đã được sửa tiếp, hoàn tác sẽ mất phần sửa sau"
    if before.platform not in reverse.CAN or before.platform != after.platform:
        return "Loại thiết bị này chưa hỗ trợ hoàn tác tự động"
    vendor = runs_plan.PLATFORMS.get(after.platform, "")
    return _device_refusal(entry.device, verify=verify, vendor=vendor)


def restore_refusal(copy, *, verify=False):
    """Nạp nguyên file. Chỉ MikroTik làm tự động, hãng khác làm theo hướng dẫn."""
    if copy.platform != Seen.MIKROTIK:
        return "Hãng này khôi phục theo hướng dẫn từng bước"
    if getattr(copy, "restore", None) is None:
        return "Bản này không có file .backup"
    return _device_refusal(copy.device, verify=verify, vendor=Platform.MIKROTIK)


def refusal(row, *, verify=False):
    if row.copy is None:
        return "Bản cấu hình cần về đã bị xoá"
    if row.kind == Rollback.Kind.UNDO:
        return undo_refusal(row.entry, verify=verify)
    return restore_refusal(row.copy, verify=verify)
