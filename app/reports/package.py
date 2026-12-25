"""Kiểm tra file mẫu Word, Excel trước khi nhận.

File mẫu do người ngoài gửi tới nên chỉ nhận đúng những phần đã biết là an toàn: phần nào lạ thì
từ chối cả file. EveSystem chỉ thay chữ trong file, không chạy nội dung nào bên trong, nhưng file
xuất ra được gửi cho quản lý mở bằng Word, Excel nên không được mang theo thứ gì tự chạy.
"""

import io
import re
import zipfile
import zlib

from lxml import etree

MAX_MB = 5
MOST_PARTS = 1000
MOST_INSIDE = 50 * 1024 * 1024

WORD, EXCEL = "docx", "xlsx"
_MAIN = "application/vnd.openxmlformats-officedocument."
MAIN = {
    f"{_MAIN}wordprocessingml.document.main+xml": WORD,
    f"{_MAIN}spreadsheetml.sheet.main+xml": EXCEL,
}
TYPE = {
    WORD: f"{_MAIN}wordprocessingml.document",
    EXCEL: f"{_MAIN}spreadsheetml.sheet",
}
CONTENT_TYPES = "[Content_Types].xml"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

# Đoạn cuối của kiểu liên kết giữa các phần trong file.
KNOWN_LINKS = set(
    "officeDocument core-properties extended-properties custom-properties thumbnail styles"
    " stylesWithEffects settings webSettings fontTable font theme numbering header footer"
    " footnotes endnotes comments commentsExtended commentsIds commentsExtensible people image"
    " hyperlink customXml customXmlProps worksheet sharedStrings calcChain drawing vmlDrawing"
    " printerSettings table glossaryDocument".split()
)
# Lệnh trường của Word được phép. DDE, INCLUDETEXT, LINK và lệnh lạ khác thì không nhận.
KNOWN_FIELDS = set(
    "PAGE NUMPAGES SECTION SECTIONPAGES DATE TIME CREATEDATE SAVEDATE PRINTDATE TOC REF PAGEREF"
    " HYPERLINK STYLEREF SEQ AUTHOR TITLE SUBJECT FORMTEXT".split()
)
_BAD_FORMULA = re.compile(r"\||\b(?:CALL|REGISTER|EXEC|RTD|WEBSERVICE|DDE|IMAGE)\b", re.IGNORECASE)
_BAD_TYPE = re.compile(r"macro|vba|activex|oleobject|addin|template", re.IGNORECASE)


class Refused(Exception):
    """Không nhận file này. Chữ trong lỗi hiện thẳng cho người dùng."""


def parse(data):
    """Đọc XML mà không mở địa chỉ, file nào khác."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        root = etree.fromstring(data, parser)
    except (etree.XMLSyntaxError, ValueError):
        raise Refused("File bị hỏng, mở bằng Word hoặc Excel, lưu lại rồi thử lần nữa") from None
    if root.getroottree().docinfo.doctype:
        raise Refused("File có phần khai báo DTD nên không nhận")
    return root


def dump(root):
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def read(data):
    """{tên phần: nội dung}, đúng thứ tự trong file."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as box:
            items = box.infolist()
            names = [item.filename for item in items]
            if len(items) > MOST_PARTS or sum(item.file_size for item in items) > MOST_INSIDE:
                raise Refused("File chứa quá nhiều nội dung bên trong")
            if len({name.casefold() for name in names}) != len(names):
                raise Refused("File có hai phần trùng tên nên không nhận")
            if any(item.flag_bits & 1 for item in items):
                raise Refused("File đang đặt mật khẩu. Bỏ mật khẩu rồi tải lên lại")
            return {item.filename: box.read(item) for item in items if not item.is_dir()}
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, OSError, ValueError):
        raise Refused("Đây không phải file Word .docx, Excel .xlsx") from None


def write(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as box:
        for name, content in parts.items():
            box.writestr(name, content)
    return out.getvalue()


def _kind(parts):
    if CONTENT_TYPES not in parts:
        raise Refused("Đây không phải file Word .docx, Excel .xlsx")
    types = [row.get("ContentType") or "" for row in parse(parts[CONTENT_TYPES])]
    kinds = {MAIN[name] for name in types if name in MAIN}
    if len(kinds) != 1 or any(_BAD_TYPE.search(name) for name in types):
        raise Refused(
            "Chỉ nhận file .docx, .xlsx không có macro, không có đối tượng nhúng."
            " Trong Word, Excel chọn Save As rồi lưu lại đúng loại này"
        )
    return kinds.pop()


def _check_links(name, root):
    for row in root:
        kind = (row.get("Type") or "").rstrip("/").rpartition("/")[2]
        if kind not in KNOWN_LINKS:
            raise Refused(f"File có thành phần không nhận được: {kind[:40] or name[:40]}")
        target = (row.get("Target") or "").strip().lower()
        if (row.get("TargetMode") or "").lower() == "external":
            if kind != "hyperlink" or not target.startswith(("http://", "https://", "mailto:")):
                raise Refused("File lấy nội dung từ nơi khác. Chèn thẳng hình vào file, đừng link")


def _check_field(text):
    word = text.split()[0].upper() if text.split() else ""
    if word not in KNOWN_FIELDS:
        raise Refused(f"File có lệnh trường không nhận được: {word[:30] or 'trống'}")


def _check_fields(root):
    """Lệnh trường có thể bị cắt ra nhiều đoạn, lồng nhau. Ghép đủ rồi mới xét."""
    stack = []
    for node in root.iter(f"{W}fldChar", f"{W}instrText", f"{W}delInstrText", f"{W}fldSimple"):
        if node.tag == f"{W}fldSimple":
            _check_field(node.get(f"{W}instr") or "")
        elif node.tag != f"{W}fldChar":
            if not stack:
                raise Refused("File có lệnh trường sai cách viết")
            stack[-1][0] += node.text or ""
        elif (step := node.get(f"{W}fldCharType")) == "begin":
            stack.append(["", False])
        elif stack and step == "separate":
            _check_field(stack[-1][0])
            stack[-1][1] = True
        elif stack:
            text, seen = stack.pop()
            if not seen:
                _check_field(text)
    if stack:
        raise Refused("File có lệnh trường sai cách viết")


def _check_formulas(root):
    for node in root.iter(f"{S}f", f"{S}definedName", f"{S}formula1", f"{S}formula2"):
        if _BAD_FORMULA.search(node.text or ""):
            raise Refused("File có công thức gọi ra ngoài nên không nhận")


def _forget_template(parts):
    """Word ghi lại file .dotx đã dùng để soạn. Bỏ dòng này, không thì mở ra Word đi tìm file đó."""
    links = "word/_rels/settings.xml.rels"
    if links not in parts or "word/settings.xml" not in parts:
        return
    root, setup = parse(parts[links]), parse(parts["word/settings.xml"])
    found = [row for row in root if (row.get("Type") or "").endswith("/attachedTemplate")]
    for row in [*found, *(list(setup.iter(f"{W}attachedTemplate")) if found else [])]:
        row.getparent().remove(row)
    if found:
        parts[links], parts["word/settings.xml"] = dump(root), dump(setup)


def check(data):
    """Trả về (loại file, các phần). Không đạt thì báo Refused."""
    if len(data) > MAX_MB * 1024 * 1024:
        raise Refused(f"File lớn hơn {MAX_MB} MB")
    parts = read(data)
    kind = _kind(parts)
    _forget_template(parts)
    for name, content in parts.items():
        if name.lower().endswith((".xml", ".rels", ".vml")):
            root = parse(content)
            if name.lower().endswith(".rels"):
                _check_links(name, root)
            elif kind == WORD:
                _check_fields(root)
            else:
                _check_formulas(root)
        elif name.lower().endswith(".bin") and "/printersettings/" not in f"/{name.lower()}":
            raise Refused("File có đối tượng nhúng nên không nhận")
    return kind, parts
