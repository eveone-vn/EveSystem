"""Đọc chữ trong tài liệu. Chạy ở tiến trình riêng, không dính tới Django.

File do người ngoài soạn có thể cố ý làm treo hoặc ngốn hết bộ nhớ. Tiến trình này tự
giới hạn mình trước khi đọc, có hỏng cũng không kéo theo trang web.
Nhận file qua stdin, trả JSON {"parts": [...], "cut": bool} hoặc {"error": "..."}.
"""

import json
import re
import resource
import sys
import zipfile
from io import BytesIO
from xml.etree import ElementTree

MEMORY = 512 * 1024 * 1024
SECONDS = 20
MAX_CHARS = 2_000_000
MAX_PARTS = 2_000
PART = 3_000
MAX_PACKED = 1_000
MAX_UNPACKED = 80 * 1024 * 1024
FAR_ROW = 100_000
FAR_COLUMN = 500
CELL = re.compile(rb'<(?:\w+:)?(?:c|row)\b[^>]*?\sr\s*=\s*["\']([A-Za-z]*)(\d+)["\']')
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Problem(Exception):
    """Lý do không đọc được, viết cho người dùng."""


def chunks(blocks, name):
    """Gom đoạn văn thành phần khoảng 3.000 ký tự. name: hàm đặt tên theo số thứ tự."""
    held, size, number = [], 0, 1
    for block in blocks:
        for start in range(0, max(len(block), 1), PART):
            piece = block[start : start + PART]
            if held and size + len(piece) > PART:
                yield name(number), "\n".join(held)
                held, size, number = [], 0, number + 1
            held.append(piece)
            size += len(piece) + 1
    if held:
        yield name(number), "\n".join(held)


def text(data):
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        content = data.decode(encoding)
    except UnicodeDecodeError:
        raise Problem("File chữ không phải UTF-8. Mở bằng Notepad, lưu lại dạng UTF-8") from None
    if "\0" in content:
        raise Problem("File này không phải file chữ")
    yield from chunks(content.splitlines(), lambda n: f"Phần {n}")


def pdf(data):
    from pypdf import PdfReader
    from pypdf.errors import FileNotDecryptedError

    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Problem("PDF đang đặt mật khẩu. Bỏ mật khẩu rồi tải lại")
        for number, page in enumerate(reader.pages, start=1):
            yield f"Trang {number}", page.extract_text() or ""
    except FileNotDecryptedError:
        raise Problem("PDF đang đặt mật khẩu. Bỏ mật khẩu rồi tải lại") from None


def package(data, main):
    """Mở file Office, từ chối macro, file nén bung quá lớn."""
    try:
        archive = zipfile.ZipFile(BytesIO(data))
        parts = archive.infolist()
        names = {part.filename for part in parts}
        if len(parts) > MAX_PACKED or main not in names:
            raise Problem("File không đúng loại như tên của nó")
        if any(name.lower().endswith("vbaproject.bin") for name in names):
            raise Problem("File có macro, không nhận. Lưu lại dạng không macro")
        total = 0
        for part in parts:
            with archive.open(part) as stream:
                # Đọc thật thay vì tin kích thước ghi trong file.
                content = stream.read(MAX_UNPACKED - total + 1)
            total += len(content)
            if total > MAX_UNPACKED:
                raise Problem("File bung ra quá lớn, không nhận")
            if part.filename.endswith((".xml", ".rels")):
                yield part.filename, content
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError):
        raise Problem("Không mở được file. Lưu lại file, bỏ mật khẩu rồi thử lại") from None


def _paragraph(node):
    out = []
    for item in node.iter():
        if item.tag == f"{W}t":
            out.append(item.text or "")
        elif item.tag == f"{W}tab":
            out.append("\t")
        elif item.tag in (f"{W}br", f"{W}cr"):
            out.append("\n")
    return "".join(out)


def _word_blocks(node):
    for item in node:
        if item.tag == f"{W}p":
            yield _paragraph(item)
        elif item.tag == f"{W}tbl":
            for row in item.iter(f"{W}tr"):
                cells = (" ".join(map(_paragraph, c.iter(f"{W}p"))) for c in row.iter(f"{W}tc"))
                yield f"| {' | '.join(cells)} |"
        else:
            yield from _word_blocks(item)


def docx(data):
    main = dict(package(data, "word/document.xml"))["word/document.xml"]
    if b"<!DOCTYPE" in main or b"<!ENTITY" in main or main[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raise Problem("File có cấu trúc lạ, không nhận")
    try:
        root = ElementTree.fromstring(main)  # noqa: S314 (đã chặn DOCTYPE, ENTITY ở trên)
    except ElementTree.ParseError:
        raise Problem("File bị hỏng") from None
    yield from chunks(_word_blocks(root), lambda n: f"Phần {n}")


def _column(letters):
    number = 0
    for char in letters.upper():
        number = number * 26 + char - 64
    return number


def xlsx(data):
    from python_calamine import CalamineError, load_workbook

    for _, content in package(data, "xl/workbook.xml"):
        for letters, row in CELL.findall(content):
            if int(row[:9]) > FAR_ROW or _column(letters[:4]) > FAR_COLUMN:
                raise Problem("File có ô nằm quá xa. Chép dữ liệu sang file mới rồi thử lại")
    try:
        book = load_workbook(BytesIO(data))
        for sheet in book.sheet_names:
            rows = (
                "| " + " | ".join("" if v is None else str(v) for v in row) + " |"
                for row in book.get_sheet_by_name(sheet).to_python(skip_empty_area=True)
                if any(v not in (None, "") for v in row)
            )
            yield from chunks(rows, lambda n, sheet=sheet: f"{sheet[:60]}, phần {n}")
    except CalamineError:
        raise Problem("Không đọc được file Excel này") from None


READERS = {"pdf": pdf, "docx": docx, "xlsx": xlsx, "md": text, "txt": text}


def read(kind, data):
    parts, size = [], 0
    for label, content in READERS[kind](data):
        content = content.replace("\0", "").strip()
        if not content:
            continue
        if len(parts) >= MAX_PARTS or size + len(content) > MAX_CHARS:
            return {"parts": parts, "cut": True}
        size += len(content)
        parts.append({"label": label, "text": content})
    return {"parts": parts, "cut": False}


def main():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        result = read(sys.argv[1], sys.stdin.buffer.read())
    except Problem as problem:
        result = {"error": str(problem)}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
