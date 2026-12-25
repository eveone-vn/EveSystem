"""Đề xuất nâng cấp hệ thống ra Word, Excel, PDF: phương án đang chọn, thông số, cách tính, giá."""

from io import BytesIO
from tempfile import TemporaryFile

from django.utils import timezone

from core.pdf import render
from core.xlsx import add_table, workbook
from reports.word import line, pack, table

from .criteria import num
from .study import total_text

LABEL = "Nội bộ"
NOTE = (
    "Bản tự đánh giá để lên kế hoạch, không thay cho chứng nhận ISO hay hồ sơ đề xuất cấp độ. "
    "Giá do người lập điền theo báo giá, EveSystem không tự ghi giá, không tự chọn model."
)
NO_PRICE = "Chưa có"


def _money(value):
    return num(value) if value else NO_PRICE


class Proposal:
    def __init__(self, study, user):
        self.study, self.site = study, study.site
        self.now, self.after = study.now, study.after
        self.title = f"Đề xuất nâng cấp hệ thống, {study.site}"
        self.author, self.made_at = user.get_full_name() or user.get_username(), timezone.now()
        self.plan = study.choice.get_tier_display()
        self.bought = [item for item in study.chosen if item.is_bought]
        self.config = [item for item in study.chosen if not item.is_bought]
        self.stages = [stage for stage in study.stages if stage.items]
        self.label, self.note = LABEL, NOTE

    @property
    def rows(self):
        """[(hạng mục, đơn giá, thành tiền)] của phần phải mua."""
        prices = [(item, self.study.price(item)) for item in self.bought]
        return [(item, price, price * item.count if price else None) for item, price in prices]

    @property
    def priced(self):
        """Như rows, số tiền đã viết thành chữ."""
        return [
            {"item": item, "price": _money(price), "money": _money(money)}
            for item, price, money in self.rows
        ]

    @property
    def summary(self):
        need = self.study.facts.need
        changed = self.study.changes
        plan = f"{self.plan}, đã đổi {changed} hạng mục" if changed else self.plan
        return [
            ("Phương án", plan),
            ("Điểm hiện tại", _score(self.now)),
            ("Điểm sau khi làm xong", _score(self.after)),
            ("Mục bắt buộc chưa đạt", f"{len(self.now.must_left)}, làm xong còn "
             f"{len(self.after.must_left)}"),
            ("Mục tiêu", f"{need.get_rank_display()}, TCVN 14423:2026"),
            ("Tổng giá", total_text(self.study)),
        ]  # fmt: skip


def _score(card):
    return f"{card.points} trên 100, {card.grade.lower()}" if card.points is not None else "Chưa rõ"


def word(study, user):
    data = Proposal(study, user)
    made = f"{timezone.localtime(data.made_at):%d/%m/%Y}"
    body = [
        line(f"{LABEL}. {data.title}", "Title"),
        line(f"Ngày lập {made}, người lập {data.author}"),
        table(data.summary, (4, 8), head_row=False, head_column=True),
        line("Thiết bị, dịch vụ cần mua", "Heading1"),
    ]
    if data.rows:
        rows = [("STT", "Hạng mục", "Số lượng", "Đơn giá, đồng", "Thành tiền, đồng")]
        rows += [
            (str(at), row["item"].title, f"{row['item'].count} {row['item'].unit}",
             row["price"], row["money"])
            for at, row in enumerate(data.priced, 1)
        ]  # fmt: skip
        body.append(table(rows, (1, 6, 2, 3, 3)))
        rows = [("Hạng mục", "Vì sao", "Thông số tối thiểu", "Cách tính")]
        rows += [(row.title, row.why, "; ".join(row.specs), row.math) for row in data.bought]
        body.append(table(rows, (3, 4, 4, 4)))
    else:
        body.append(line("Phương án này không phải mua gì."))
    body.append(line("Việc cấu hình, không phải mua", "Heading1"))
    if data.config:
        rows = [("Việc", "Vì sao", "Khi triển khai")]
        rows += [(item.title, item.why, item.risk) for item in data.config]
        body.append(table(rows, (4, 5, 5)))
    else:
        body.append(line("Không có."))
    body.append(line("Lộ trình", "Heading1"))
    for stage in data.stages:
        body.append(line(f"{stage.name}: {stage.points} điểm khi xong", bold=True))
        body += [line(f"• {item.title}") for item in stage.items]
    body.append(line(NOTE))
    return BytesIO(pack("".join(body)))


def excel(study, user):
    data = Proposal(study, user)
    file = TemporaryFile()  # noqa: SIM115 (trả về cho trình duyệt đọc rồi mới đóng)
    with workbook(file) as book:
        made = [("Phân loại", LABEL), ("Địa điểm", str(data.site)), ("Lập lúc", data.made_at)]
        made += [("Người lập", data.author), *data.summary, ("Lưu ý", NOTE)]
        add_table(book, "Tổng hợp", [("Mục", 28), ("Nội dung", 70)], made)
        columns = [("Hạng mục", 44), ("Loại", 12), ("Số lượng", 10), ("Đơn vị", 10)]
        columns += [("Đơn giá, đồng", 18), ("Thành tiền, đồng", 18), ("Chặng", 18)]
        columns += [("Vì sao", 60), ("Thông số tối thiểu", 60), ("Cách tính", 60)]
        rows = [
            (item.title, item.act_name, item.count, item.unit, price, money, item.stage_name,
             item.why, "\n".join(item.specs), item.math)
            for item, price, money in data.rows
        ]  # fmt: skip
        add_table(book, "Cần mua", columns, rows)
        columns = [("Việc", 44), ("Chặng", 18), ("Vì sao", 60), ("Làm gì", 60), ("Lưu ý", 60)]
        rows = [
            (item.title, item.stage_name, item.why, "\n".join(item.specs), item.risk)
            for item in data.config
        ]
        add_table(book, "Việc cấu hình", columns, rows)
        columns = [("Nhóm", 26), ("Tiêu chí", 50), ("Kết quả", 14), ("Bằng chứng", 80)]
        columns += [("Căn cứ", 44)]
        rows = [
            (group.name, row.criterion.title, row.label, row.found.text, row.criterion.basis)
            for group in data.now.groups
            for row in group.results
        ]
        add_table(book, "Kết quả chấm", columns, rows)
    file.seek(0)
    return file


def pdf(study, user):
    return render("assess/pdf.html", {"data": Proposal(study, user)})


KINDS = {"docx": word, "xlsx": excel, "pdf": pdf}
