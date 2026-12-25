"""Chấm điểm theo quy tắc cố định. Cùng dữ liệu thì luôn ra cùng một điểm, AI không tham gia."""

from dataclasses import dataclass, field
from functools import cached_property

from diagram.health import State

from .criteria import BAD, CRITERIA, GOOD, GROUPS, NONE, STATES, UNKNOWN, Criterion, Found, day

GRADES = ((90, "Tốt", "ok"), (75, "Khá", "ok"), (50, "Cần cải thiện", "warning"))
WORST = ("Rủi ro cao", "danger")
CAPPED = ("Cần cải thiện", "warning")


@dataclass
class Result:
    criterion: Criterion
    found: Found
    is_must: bool
    # Có khi kết quả lấy từ lời khai của quản trị viên.
    statement: object = None

    @property
    def key(self):
        return self.criterion.key

    @property
    def state(self):
        return self.found.state

    @property
    def label(self):
        return STATES[self.state][0]

    @property
    def level(self):
        return STATES[self.state][1]

    @property
    def sign(self):
        """Cho mẫu parts/state.html."""
        return State(self.label, self.level)

    @property
    def can_say(self):
        """Khai tay được khi EveSystem không tự biết, hoặc sửa lại điều đã khai."""
        return self.criterion.valid is not None and (self.state == UNKNOWN or self.statement)


def weights(book):
    return {key: book.weights.get(key, weight) for key, _, weight, _ in GROUPS}


def used(need, book):
    """Tiêu chí áp dụng cho cấp độ đang chọn, chưa bị tắt."""
    return [row for row in CRITERIA if row.rank <= need.rank and row.key not in book.off]


def _said(criterion, facts):
    row = facts.statements.get(criterion.key)
    if criterion.valid is None or row is None:
        return None, ""
    if facts.today - row.on > criterion.valid:
        return None, f" Lời khai ngày {day(row.on)} đã quá hạn, cần kiểm tra lại."
    return row, ""


def look(criterion, facts):
    found = criterion.check(facts)
    row, note = None, ""
    # Điều EveSystem tự thấy luôn đứng trên lời khai.
    if found.state == UNKNOWN:
        row, note = _said(criterion, facts)
    if row:
        name = row.user.get_full_name() or row.user.get_username()
        text = f"{row.text.rstrip('.')}. {name} khai ngày {day(row.on)}."
        found = Found(GOOD if row.is_good else BAD, text)
    else:
        found.text += note
    must = 0 < criterion.must_from <= facts.need.rank
    return Result(criterion, found, must, row)


def look_all(facts):
    return [look(row, facts) for row in used(facts.need, facts.book)]


@dataclass
class Group:
    key: str
    name: str
    icon: str
    weight: int
    results: list
    solved: set

    def _state(self, row):
        return GOOD if row.key in self.solved else row.state

    def count(self, state):
        return sum(self._state(row) == state for row in self.results)

    @property
    def good(self):
        return self.count(GOOD)

    @property
    def total(self):
        """Không tính tiêu chí không áp dụng."""
        return len(self.results) - self.count(NONE)

    @cached_property
    def share(self):
        """Phần đạt, 0 tới 1. None khi chưa có tiêu chí nào đủ dữ liệu."""
        rows = [(row.criterion.weight, self._state(row)) for row in self.results]
        full = sum(weight for weight, state in rows if state in (GOOD, BAD))
        return sum(weight for weight, state in rows if state == GOOD) / full if full else None

    @property
    def percent(self):
        return round(100 * (self.share or 0))


@dataclass
class Card:
    """Điểm của một địa điểm. solved: các tiêu chí sẽ đạt khi làm xong phần đang chọn."""

    results: list
    weights: dict
    solved: set = field(default_factory=set)

    @cached_property
    def groups(self):
        return [
            Group(key, name, icon, self.weights[key], rows, self.solved)
            for key, name, _, icon in GROUPS
            if (rows := [row for row in self.results if row.criterion.group == key])
        ]

    @cached_property
    def points(self):
        """None khi chưa có tiêu chí nào đủ dữ liệu."""
        known = [group for group in self.groups if group.share is not None and group.weight]
        total = sum(group.weight for group in known)
        if not total:
            return None
        return round(100 * sum(group.weight * group.share for group in known) / total)

    def count(self, state):
        return sum(group.count(state) for group in self.groups)

    @property
    def good(self):
        return self.count(GOOD)

    @property
    def bad(self):
        return self.count(BAD)

    @property
    def unknown(self):
        return self.count(UNKNOWN)

    @cached_property
    def must_left(self):
        """Mục bắt buộc chưa đạt hoặc chưa rõ."""
        return [
            row
            for row in self.results
            if row.is_must and row.key not in self.solved and row.state in (BAD, UNKNOWN)
        ]

    @property
    def coverage(self):
        """Phần trăm tiêu chí có đủ dữ liệu."""
        total = self.good + self.bad + self.unknown
        return round(100 * (self.good + self.bad) / total) if total else 0

    @cached_property
    def _grade(self):
        if self.points is None:
            return "Chưa chấm được", ""
        found = next((row[1:] for row in GRADES if self.points >= row[0]), WORST)
        # Còn thiếu mục bắt buộc thì điểm cao mấy cũng chưa xếp Khá, Tốt.
        return CAPPED if self.must_left and self.points >= GRADES[1][0] else found

    @property
    def grade(self):
        return self._grade[0]

    @property
    def level(self):
        return self._grade[1]

    @property
    def states(self):
        return {row.key: row.state for row in self.results}


def card(facts, results=None, solved=()):
    return Card(results or look_all(facts), weights(facts.book), set(solved))
