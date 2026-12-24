"""Bộ file để khôi phục một thiết bị: cấu hình dạng chữ, file nguyên thiết bị, hướng dẫn."""

import io
import re
import zipfile
from dataclasses import dataclass

from django.utils import timezone

from . import files, guides

READ_FIRST = "ĐỌC TRƯỚC.txt"
UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def safe_name(text):
    """Tên file dùng được trên Windows, giữ nguyên chữ có dấu."""
    return UNSAFE.sub("-", text).strip(" .-")[:80] or "thiet-bi"


@dataclass
class Item:
    name: str
    data: bytes


def _restore_of(copy):
    return getattr(copy, "restore", None)


def names(copy):
    """(tên file cấu hình dạng chữ, tên file nguyên thiết bị hoặc chuỗi rỗng)."""
    name = safe_name(copy.device.name)
    name += f"_{timezone.localtime(copy.taken_at):%Y-%m-%d_%H%M%S}"
    backup = ""
    if _restore_of(copy):
        # FortiGate có hai file .conf nên phải khác tên.
        ending = "backup" if copy.platform == guides.Platform.MIKROTIK else "conf"
        backup = f"{name}_nguyen-thiet-bi.{ending}"
    return f"{name}.{guides.ending(copy)}", backup


def items(copy):
    """(các file, các dòng hướng dẫn). Ném FileBroken khi file trong kho hỏng."""
    name, backup = names(copy)
    text = Item(name, files.read(copy))
    found, password = [text], ""
    if row := _restore_of(copy):
        data, password = files.read_restore(copy)
        found.append(Item(backup, data))
    head = [
        f"{copy.device.name}, {copy.device.get_kind_display()}",
        f"Lấy lúc {timezone.localtime(copy.taken_at):%H:%M %d/%m/%Y}, "
        f"còn đúng tới {timezone.localtime(copy.last_seen):%H:%M %d/%m/%Y}",
    ]
    if row:
        head += [f"Model: {row.model}", f"Firmware: {row.firmware}", f"Số serial: {row.serial}"]
    if password:
        head.append(f"Mật khẩu mở {backup}: {password}")
    if copy.pin_note:
        head.append(f"Ghi chú: {copy.pin_note}")
    lines = guides.steps(copy.platform, text.name, backup)
    head += ["", "Cách khôi phục:", *(f"{n}. {line}" for n, line in enumerate(lines, 1))]
    if not guides.is_tried(copy.platform, bool(backup)):
        head.append("Viết theo tài liệu của hãng, EveSystem chưa thử trên thiết bị thật.")
    return found, head


def notes(sections, intro=()):
    """Nội dung file ĐỌC TRƯỚC.txt, có BOM để Notepad đọc đúng tiếng Việt."""
    parts = ["\r\n".join(lines) for lines in ([*intro], *sections) if lines]
    return ("\ufeff" + ("\r\n\r\n" + "-" * 60 + "\r\n\r\n").join(parts) + "\r\n").encode()


def as_zip(copy):
    """Bộ khôi phục của một bản, tải về từ trang web. Không mã hoá."""
    found, lines = items(copy)
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as box:
        for item in found:
            box.writestr(item.name, item.data)
        box.writestr(READ_FIRST, notes([lines]))
    return file.getvalue()
