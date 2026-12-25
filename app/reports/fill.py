"""Điền số liệu vào file mẫu Word, Excel.

Trong mẫu ghi {{ten_o}}. Ô dạng {{su_co.ten}} phải nằm trong một hàng của bảng: hàng đó được lặp
lại, mỗi dòng số liệu một hàng. Mọi phần khác của file giữ nguyên.
"""

import copy
import re

from core.xlsx import fit

from .package import EXCEL, WORD, Refused, S, W, dump, parse, write

MARK = re.compile(r"\{\{\s*([a-z0-9_]+(?:\.[a-z0-9_]+)?)\s*\}\}", re.IGNORECASE)
NOTHING = "Không có"
# Hàng lặp được chép ra cho từng dòng số liệu nên một mẫu quá nặng sẽ làm đầy bộ nhớ.
MOST_BOXES = 1000
MOST_REPEATED = 5000
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_WORD_PART = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")
_SHEET_PART = re.compile(r"xl/worksheets/[^/]+\.xml")
# Ký tự XML không chứa được.
_UNUSABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_CELL = re.compile(r"(\$?[A-Z]{1,3}\$?)(\d+)")


def _clean(value):
    return _UNUSABLE.sub("", str(value))


def _names(text):
    return [name.lower() for name in MARK.findall(text)]


def _group(names):
    """Nhóm của hàng lặp, hoặc rỗng."""
    groups = {name.partition(".")[0] for name in names if "." in name}
    if len(groups) > 1:
        raise Refused(f"Một hàng chỉ dùng được một nhóm, đang có: {', '.join(sorted(groups))}")
    return groups.pop() if groups else ""


def _rows(values, group):
    """Số liệu của từng hàng. Không có dòng nào thì vẫn còn một hàng ghi Không có."""
    found = [{f"{group}.{key}": value for key, value in row.items()} for row in values[group]]
    return found or [None]


def _replace(text, values, used=None):
    def one(match):
        name = match[1].lower()
        if values is None:
            first, used[:] = not used, [True]
            return NOTHING if first and "." in name else ""
        return _clean(values.get(name, match[0]))

    return MARK.sub(one, text)


# Word


def _own(node, tag, stop):
    """Các phần tử tag nằm trong node, bỏ phần thuộc về một stop khác lồng bên trong."""
    for child in node.iter(tag):
        above = child.getparent()
        while above is not node and above.tag != stop:
            above = above.getparent()
        if above is node:
            yield child


def _paragraph(paragraph, change):
    """Word hay cắt một ô thành nhiều đoạn chữ. Ghép lại để tìm, thay xong để vào đoạn đầu."""
    texts = list(_own(paragraph, f"{W}t", f"{W}p"))
    whole = "".join(text.text or "" for text in texts)
    marks = list(MARK.finditer(whole))
    if not marks:
        return
    # Tính trước theo thứ tự đọc, thay từ cuối lên để vị trí phía trước không bị lệch.
    news = [change(mark[0]) for mark in marks]
    for mark, new in zip(reversed(marks), reversed(news), strict=True):
        at = 0
        for text in texts:
            old = text.text or ""
            start, end = max(mark.start() - at, 0), min(mark.end() - at, len(old))
            at += len(old)
            if start < end:
                text.text = old[:start] + new + old[end:]
                new = ""
    for text in texts:
        _lines(text)


def _lines(text):
    """Chữ có xuống dòng thì tách thành các đoạn, giữa chúng là thẻ xuống dòng của Word."""
    lines = (text.text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    text.text = lines[0]
    text.set(SPACE, "preserve")
    for line in reversed(lines[1:]):
        more = copy.copy(text)
        more.text, more.tail = line, None
        text.addnext(more)
        text.addnext(text.makeelement(f"{W}br"))


def _row_names(row):
    names = []
    for paragraph in _own(row, f"{W}p", f"{W}tr"):
        names += _names("".join(t.text or "" for t in _own(paragraph, f"{W}t", f"{W}p")))
    return names


def _word(parts, values):
    for name in filter(_WORD_PART.fullmatch, list(parts)):
        root = parse(parts[name])
        rows, groups = list(root.iter(f"{W}tr")), {}
        for row in rows:
            groups[row] = _group(_row_names(row))
        # Hàng thường trước, hàng lặp sau, để chữ {{...}} nằm sẵn trong số liệu không bị thay tiếp.
        repeated = {row for row in rows if groups[row]}
        for paragraph in root.iter(f"{W}p"):
            if repeated.isdisjoint(paragraph.iterancestors(f"{W}tr")):
                _paragraph(paragraph, lambda text: _replace(text, values))
        # Từ trong ra ngoài, vì bảng có thể lồng trong bảng.
        for row in reversed(rows):
            if groups[row]:
                _repeat(row, _rows(values, groups[row]), values)
        parts[name] = dump(root)


def _repeat(row, rows, values):
    for data in rows:
        new = copy.deepcopy(row)
        new.tail = None
        for node in new.iter():
            # Mã riêng của từng đoạn, chép ra thì trùng nhau.
            for key in [key for key in node.attrib if key.endswith(("}paraId", "}textId"))]:
                del node.attrib[key]
        used, merged = [], None if data is None else values | data
        for paragraph in new.iter(f"{W}p"):
            _paragraph(paragraph, lambda text, m=merged, u=used: _replace(text, m, u))
        row.addprevious(new)
    row.getparent().remove(row)


# Excel


def _shared(parts):
    if "xl/sharedStrings.xml" not in parts:
        return []
    return [_string(item) for item in parse(parts["xl/sharedStrings.xml"]).iter(f"{S}si")]


def _string(item):
    """Chữ của một ô, bỏ phần phiên âm tiếng Nhật."""
    return "".join(
        text.text or "" for text in item.iter(f"{S}t") if text.getparent().tag != f"{S}rPh"
    )


def _cell_text(cell, shared):
    if cell.get("t") == "s":
        value = cell.find(f"{S}v")
        try:
            return shared[int(value.text)]
        except (AttributeError, TypeError, ValueError, IndexError):
            return ""
    if cell.get("t") == "inlineStr":
        return _string(cell)
    return ""


def _set_cell(cell, value):
    for child in list(cell):
        cell.remove(child)
    if isinstance(value, int):
        cell.attrib.pop("t", None)
        cell.append(cell.makeelement(f"{S}v"))
        cell[0].text = str(value)
        return
    # Kiểu chữ nên giá trị bắt đầu bằng dấu = không thành công thức.
    cell.set("t", "inlineStr")
    inside, text = cell.makeelement(f"{S}is"), cell.makeelement(f"{S}t")
    text.text = fit(value)
    text.set(SPACE, "preserve")
    inside.append(text)
    cell.append(inside)


def _fill_cells(row, shared, values):
    used = []
    for cell in row.iter(f"{S}c"):
        text = _cell_text(cell, shared)
        if not MARK.search(text):
            continue
        whole = MARK.fullmatch(text.strip())
        value = values.get(whole[1].lower()) if whole and values else None
        # Cả ô chỉ có một con số thì giữ kiểu số để còn tính, vẽ được.
        is_number = isinstance(value, int) and not isinstance(value, bool)
        _set_cell(cell, value if is_number else _replace(text, values, used))


class _Moves:
    """Hàng lặp thêm bao nhiêu hàng thì mọi thứ phía dưới dời xuống bấy nhiêu."""

    def __init__(self):
        self.extra = {}

    def start(self, number):
        return number + sum(more for row, more in self.extra.items() if row < number)

    def end(self, number):
        return number + sum(more for row, more in self.extra.items() if row <= number)

    def area(self, text):
        """Dời một vùng dạng A1, A1:C9."""
        first, colon, last = text.partition(":")
        first = _CELL.sub(lambda m: f"{m[1]}{self.start(int(m[2]))}", first)
        if not colon:
            return first
        return first + ":" + _CELL.sub(lambda m: f"{m[1]}{self.end(int(m[2]))}", last)


def _span(area):
    """(hàng đầu, hàng cuối) của một vùng."""
    rows = [int(match[2]) for match in _CELL.finditer(area)]
    return min(rows, default=0), max(rows, default=0)


def _sheet(root, shared, values):
    body, moves = root.find(f"{S}sheetData"), _Moves()
    if body is None:
        return moves
    rows, groups = list(body), {}
    for row in rows:
        names = [n for cell in row.iter(f"{S}c") for n in _names(_cell_text(cell, shared))]
        groups[row] = _group(names)
    if any(groups.values()):
        _check_sheet(root, [int(row.get("r")) for row in rows if groups[row]])
    merges = root.find(f"{S}mergeCells")
    joined = [item.get("ref") for item in merges] if merges is not None else []
    added = []
    for row in rows:
        number = int(row.get("r"))
        if not groups[row]:
            _number(row, moves.start(number))
            _fill_cells(row, shared, values)
            continue
        found, top = _rows(values, groups[row]), moves.start(number)
        for step, data in enumerate(found):
            new = copy.deepcopy(row)
            _number(new, top + step)
            _fill_cells(new, shared, None if data is None else values | data)
            row.addprevious(new)
            if step:
                added += [_at(ref, top + step) for ref in joined if _span(ref) == (number, number)]
        body.remove(row)
        moves.extra[number] = len(found) - 1
    _move_areas(root, moves)
    if merges is not None:
        for ref in added:
            merges.append(merges.makeelement(f"{S}mergeCell", ref=ref))
        merges.set("count", str(len(merges)))
    return moves


def _at(area, number):
    """Cùng các cột đó, ở hàng khác."""
    return _CELL.sub(lambda match: f"{match[1]}{number}", area)


def _check_sheet(root, repeated):
    if next(root.iter(f"{S}f"), None) is not None:
        raise Refused(
            "Trang tính có hàng lặp thì không dùng công thức, vì số hàng thay đổi. Dùng ô có sẵn"
            " như {{so_su_co}} hoặc chuyển công thức sang trang tính khác"
        )
    if root.find(f"{S}tableParts") is not None:
        raise Refused(
            "Trang tính có hàng lặp thì không dùng Table. Bấm vào bảng, chọn Table Design,"
            " Convert to Range rồi tải lên lại"
        )
    for item in root.iter(f"{S}mergeCell"):
        first, last = _span(item.get("ref") or "")
        if first != last and any(first <= number <= last for number in repeated):
            raise Refused("Hàng lặp đang gộp ô với hàng khác. Bỏ gộp ô rồi tải lên lại")


def _number(row, number):
    row.set("r", str(number))
    for cell in row.iter(f"{S}c"):
        if ref := cell.get("r"):
            cell.set("r", _at(ref, number))


def _move_areas(root, moves):
    if not any(moves.extra.values()):
        return
    for item in root.iter(f"{S}mergeCell", f"{S}hyperlink", f"{S}autoFilter", f"{S}dimension"):
        area = item.get("ref") or ""
        first, last = _span(area)
        # Ô gộp trong hàng lặp thì mỗi hàng gộp riêng, không gộp cả cột.
        if item.tag == f"{S}mergeCell" and first == last:
            item.set("ref", _at(area, moves.start(first)))
        else:
            item.set("ref", moves.area(area))
    for item in root.iter(f"{S}conditionalFormatting", f"{S}dataValidation"):
        item.set("sqref", " ".join(map(moves.area, (item.get("sqref") or "").split())))


def _excel(parts, values):
    shared, moved = _shared(parts), {}
    for name in filter(_SHEET_PART.fullmatch, list(parts)):
        root = parse(parts[name])
        moved[name] = _sheet(root, shared, values)
        parts[name] = dump(root)
    book = parse(parts["xl/workbook.xml"])
    _print_areas(book, parts, moved)
    # Mở ra thì Excel tính lại công thức ở các trang khác theo số vừa điền.
    calc = book.find(f"{S}calcPr")
    if calc is not None:
        calc.set("fullCalcOnLoad", "1")
    parts["xl/workbook.xml"] = dump(book)


def _print_areas(book, parts, moved):
    """Vùng in phải dài theo bảng, không thì các hàng thêm vào bị cắt khi in."""
    links = {
        row.get("Id"): "xl/" + (row.get("Target") or "").removeprefix("/xl/")
        for row in parse(parts.get("xl/_rels/workbook.xml.rels", b"<none/>"))
    }
    sheets = [
        links.get(next((v for k, v in sheet.items() if k.endswith("}id")), ""))
        for sheet in book.iter(f"{S}sheet")
    ]
    for item in book.iter(f"{S}definedName"):
        at = item.get("localSheetId") or ""
        moves = moved.get(sheets[int(at)]) if at.isdecimal() and int(at) < len(sheets) else None
        if moves and item.get("name") == "_xlnm.Print_Area":
            sheet, mark, area = (item.text or "").rpartition("!")
            item.text = sheet + mark + moves.area(area)


# Dùng chung


def texts(kind, parts):
    """Chữ của từng đoạn, từng ô, kèm có nằm trong hàng của bảng không."""
    if kind == WORD:
        for name in filter(_WORD_PART.fullmatch, parts):
            for paragraph in parse(parts[name]).iter(f"{W}p"):
                text = "".join(t.text or "" for t in _own(paragraph, f"{W}t", f"{W}p"))
                yield text, next(paragraph.iterancestors(f"{W}tr"), None) is not None
    else:
        shared = _shared(parts)
        for name in filter(_SHEET_PART.fullmatch, parts):
            for cell in parse(parts[name]).iter(f"{S}c"):
                yield _cell_text(cell, shared), True


def _check_repeated(kind, parts):
    """Tổng số thẻ trong mọi hàng lặp. Hàng lặp lồng trong hàng lặp thì tăng theo cấp nhân."""
    size, shared = 0, _shared(parts) if kind == EXCEL else []
    for name in filter((_WORD_PART if kind == WORD else _SHEET_PART).fullmatch, parts):
        for row in parse(parts[name]).iter(f"{W}tr", f"{S}row"):
            if kind == WORD:
                names = _row_names(row)
                inner = [n for r in row.iter(f"{W}tr") if r is not row for n in _row_names(r)]
                if _group(names) and _group(inner):
                    raise Refused("Hàng lặp đang nằm trong một hàng lặp khác. Tách thành hai bảng")
            else:
                names = [n for cell in row.iter(f"{S}c") for n in _names(_cell_text(cell, shared))]
            if _group(names):
                size += sum(1 for _ in row.iter())
    if size > MOST_REPEATED:
        raise Refused("Hàng lặp có quá nhiều nội dung. Bỏ bớt cột, định dạng rồi tải lên lại")


def check(kind, parts, known):
    """known: {tên ô, tên nhóm.tên ô}. Trả về các ô đang dùng."""
    used, count = set(), 0
    for text, in_row in texts(kind, parts):
        for name in _names(text):
            count += 1
            if name not in known:
                raise Refused(f"Không có ô nào tên {{{{{name}}}}}. Xem danh sách ô bên dưới")
            if "." in name and not in_row:
                raise Refused(f"Ô {{{{{name}}}}} phải nằm trong một hàng của bảng")
            used.add(name)
    if not used:
        raise Refused("File chưa có ô nào để điền. Ghi ít nhất một ô, ví dụ {{ngay_lap}}")
    if count > MOST_BOXES:
        raise Refused(f"File có hơn {MOST_BOXES} ô để điền")
    _check_repeated(kind, parts)
    return used


def fill(kind, parts, values):
    """Nội dung file sau khi điền. values: {ô: giá trị, nhóm: [các dòng]}."""
    parts = dict(parts)
    {WORD: _word, EXCEL: _excel}[kind](parts, values)
    return write(parts)
