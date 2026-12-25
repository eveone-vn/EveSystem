"""Viết file Word từ đầu: đoạn chữ, bảng, khổ A4. Dùng cho file mẫu có sẵn, đề xuất mua sắm."""

from xml.sax.saxutils import escape

from .package import CONTENT_TYPES, clean, write

_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
# Khổ A4, lề 2 cm, đơn vị 1/20 điểm.
WIDTH = 9638

TYPES = (
    f'{_HEAD}<Types xmlns="{_PACKAGE}/content-types">'
    '<Default Extension="rels"'
    ' ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    f'<Override PartName="/word/document.xml" ContentType="{_TYPE}.document.main+xml"/>'
    f'<Override PartName="/word/styles.xml" ContentType="{_TYPE}.styles+xml"/></Types>'
)


def _links(kind, target):
    return (
        f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
        f'<Relationship Id="rId1" Type="{_OFFICE}/{kind}" Target="{target}"/></Relationships>'
    )


def _style(key, name, size, *, bold=False, color="", before=0, after=80, more=""):
    ink = f'<w:color w:val="{color}"/>' if color else ""
    return (
        f'<w:style w:type="paragraph" w:styleId="{key}"{more}><w:name w:val="{name}"/>'
        f"<w:pPr>{'<w:keepNext/>' if key == 'Heading1' else ''}"
        f'<w:spacing w:before="{before}" w:after="{after}"/></w:pPr>'
        f"<w:rPr>{'<w:b/>' if bold else ''}{ink}"
        f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr></w:style>'
    )


STYLES = (
    f'{_HEAD}<w:styles xmlns:w="{_WORD}"><w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial" w:eastAsia="Arial"/>'
    '<w:sz w:val="21"/><w:szCs w:val="21"/><w:lang w:val="vi-VN"/>'
    "</w:rPr></w:rPrDefault></w:docDefaults>"
    + _style("Normal", "Normal", 21, more=' w:default="1"')
    + _style("Title", "Title", 36, bold=True, color="0A3D7A", after=60)
    + _style("Heading1", "heading 1", 26, bold=True, color="0862D0", before=280, after=100)
    + "</w:styles>"
)


def _text(text, bold=False):
    look = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f'<w:r>{look}<w:t xml:space="preserve">{escape(clean(text))}</w:t></w:r>'


def line(text, style="Normal", bold=False):
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{_text(text, bold)}</w:p>'


def _cell(text, width, *, head=False):
    shade = '<w:shd w:val="clear" w:color="auto" w:fill="E3EEF9"/>' if head else ""
    return (
        f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}</w:tcPr>'
        f"{line(text, bold=head)}</w:tc>"
    )


def table(rows, shares, *, head_row=True, head_column=False):
    """shares: phần rộng của từng cột."""
    widths = [WIDTH * share // sum(shares) for share in shares]
    edges = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="B7C9DC"/>'
        for side in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    made = [
        '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
        f"<w:tblBorders>{edges}</w:tblBorders>"
        '<w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>',
        *(f'<w:gridCol w:w="{width}"/>' for width in widths),
        "</w:tblGrid>",
    ]
    for number, row in enumerate(rows):
        is_head = head_row and not number
        look = "<w:tblHeader/>" if is_head else ""
        cells = "".join(
            _cell(text, width, head=is_head or (head_column and not column))
            for column, (text, width) in enumerate(zip(row, widths, strict=True))
        )
        made.append(f"<w:tr><w:trPr><w:cantSplit/>{look}</w:trPr>{cells}</w:tr>")
    # Word đòi có một đoạn giữa hai bảng, sau bảng cuối.
    return "".join(made) + "</w:tbl>" + line("")


def _document(body):
    return (
        f'{_HEAD}<w:document xmlns:w="{_WORD}"><w:body>{body}<w:sectPr>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"'
        ' w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>'
    )


def pack(body):
    """Nội dung file .docx hoàn chỉnh."""
    return write(
        {
            CONTENT_TYPES: TYPES,
            "_rels/.rels": _links("officeDocument", "word/document.xml"),
            "word/document.xml": _document(body),
            "word/styles.xml": STYLES,
            "word/_rels/document.xml.rels": _links("styles", "styles.xml"),
        }
    )
