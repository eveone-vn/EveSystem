"""Xuất Second Brain thành các file Markdown trong một file zip."""

import re
import tempfile
import zipfile

from .models import Entry, Kind, Page

FILES = {
    Kind.DEVICE: "thiet-bi.md",
    Kind.SITE: "dia-diem.md",
    Kind.PROCEDURE: "quy-trinh.md",
    Kind.PLAN: "ke-hoach.md",
    Kind.TASK: "cong-viec.md",
    Kind.EXPIRY: "ngay-het-han.md",
    Kind.INCIDENT: "su-co.md",
    Kind.BACKUP: "backup.md",
    Kind.PLAYBOOK: "kich-ban-lenh.md",
    Kind.FINDING: "bao-mat.md",
    Kind.DIAGRAM: "so-do.md",
    Kind.SUBNET: "dai-ip.md",
    Kind.CONFIG: "cau-hinh.md",
    Kind.DOCUMENT: "tai-lieu.md",
}
# Tên Windows không cho đặt.
RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)\Z", re.IGNORECASE)


def file_name(title, used):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", title).strip(" .-")[:100].strip(" .") or "trang"
    if RESERVED.match(name.split(".")[0]):
        name = f"_{name}"
    unique, number = name, 2
    while unique.casefold() in used:
        unique, number = f"{name} ({number})", number + 1
    used.add(unique.casefold())
    return f"{unique}.md"


def build():
    """Trả về file zip tạm. Nội dung lấy từ chỉ mục nên đã ẩn mật khẩu."""
    file = tempfile.TemporaryFile()  # noqa: SIM115 (FileResponse tự đóng)
    used = set()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        for page in Page.objects.alive().iterator(chunk_size=100):
            archive.writestr(f"trang/{file_name(page.title, used)}", page.body + "\n")
        for kind, name in FILES.items():
            rows = Entry.objects.filter(kind=kind).order_by("title", "object_id", "part")
            with archive.open(name, "w") as out:
                out.write(f"# {kind.label}\n".encode())
                for entry in rows.only("title", "label", "body").iterator(chunk_size=200):
                    label = f", {entry.label}" if entry.label else ""
                    out.write(f"\n## {entry.title}{label}\n\n{entry.body}\n".encode())
    file.seek(0)
    return file
