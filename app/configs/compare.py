"""So sánh hai bản cấu hình, che mọi bí mật trước khi đưa ra màn hình."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from masking import secrets
from masking.mask import CLOSE, OPEN, SECRET, STRICT, TOKEN, entropy

DOTS = "●●●●●●●●"
# Nghi ngờ mà không biết chính xác chỗ nào thì che cả dòng.
WHOLE = "(dòng này có thể chứa bí mật nên che cả dòng)"
# Luật đầu tiên là chữ kiểu password đứng trước một giá trị. Các luật sau dành cho câu văn.
DOUBTFUL = next(rule for kind, rule in STRICT if kind == SECRET)
SHOWN = re.compile(rf"{DOTS}|\*{{3,}}")
# Danh sách quyền của nhóm MikroTik có tên quyền là password, không phải mật khẩu.
POLICY = re.compile(r"\bpolicy=(?:\"[a-z!,-]+\"|[a-z!,-]+)(?=\s|$)")
CONTEXT = 3
MAX_ROWS = 1500
# Trang so sánh chạy chung tiến trình với các phiên SSH, file lớn hơn sẽ làm phiên bị khựng.
MAX_TEXT = 2_000_000
# File dài thì dòng lặp nhiều không dùng làm mốc dò, nếu không phải dò nhiều phút.
LONG, MAX_REPEAT = 5000, 5


@dataclass(frozen=True)
class Row:
    """kind: bo, them, bi-mat, giong, nhay (chỗ bỏ bớt dòng giống nhau)."""

    kind: str
    number: int | None = None
    text: str = ""


def _is_doubtful(line):
    # Chỗ đã che thay bằng dấu mà luật không coi là giá trị.
    left = POLICY.sub("", SHOWN.sub(OPEN + CLOSE, line))
    if DOUBTFUL.search(left):
        return True
    # Chuỗi dài lẫn chữ hoa, chữ thường, số: giống khoá, mã băm.
    return any(
        re.search(r"\d", word) and re.search(r"[a-z]", word) and re.search(r"[A-Z]", word)
        for word in (match[0] for match in TOKEN.finditer(left))
        if entropy(word) > 3.5
    )


def masked_lines(text):
    """Số dòng giữ nguyên để so được với bản gốc."""
    parts, last = [], 0
    for secret in secrets.find(text):
        hidden = "\n".join(
            DOTS if line else "" for line in text[secret.start : secret.end].split("\n")
        )
        parts += [text[last : secret.start], hidden]
        last = secret.end
    lines = "".join([*parts, text[last:]]).split("\n")
    return [WHOLE if _is_doubtful(line) else line for line in lines]


def _blocks(old, new):
    """Các khối của SequenceMatcher. Bỏ phần đầu, phần cuối giống nhau trước cho nhanh."""
    head = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    middle = SequenceMatcher(None, old[head : len(old) - tail], new[head : len(new) - tail])
    # Dòng lặp vẫn được ghép khi nằm sát một mốc, giống cách SequenceMatcher bỏ dòng quá phổ biến.
    if len(middle.a) + len(middle.b) > LONG:
        for line in [line for line, at in middle.b2j.items() if len(at) > MAX_REPEAT]:
            del middle.b2j[line]
    yield "equal", 0, head, 0, head
    for kind, i1, i2, j1, j2 in middle.get_opcodes():
        yield kind, i1 + head, i2 + head, j1 + head, j2 + head
    yield "equal", len(old) - tail, len(old), len(new) - tail, len(new)


def _changes(old, new):
    """Trả về từng dòng đã che. old, new là bản dùng để so sánh, chưa che."""
    old, new = old.rstrip("\n"), new.rstrip("\n")
    old_lines, new_lines = old.split("\n"), new.split("\n")
    old_shown, new_shown = masked_lines(old), masked_lines(new)
    for kind, i1, i2, j1, j2 in _blocks(old_lines, new_lines):
        if kind == "equal":
            for j in range(j1, j2):
                yield Row("giong", j + 1, new_shown[j])
            continue
        left, right = list(range(i1, i2)), list(range(j1, j2))
        # Hai dòng khác nhau mà che xong lại giống nhau nghĩa là chỉ bí mật bị đổi.
        same = set()
        if len(left) == len(right):
            same = {k for k in range(len(left)) if old_shown[left[k]] == new_shown[right[k]]}
        for k, i in enumerate(left):
            if k not in same:
                yield Row("bo", i + 1, old_shown[i])
        for k, j in enumerate(right):
            yield Row("bi-mat" if k in same else "them", j + 1, new_shown[j])


def is_too_big(*texts):
    return any(len(text) > MAX_TEXT for text in texts)


def count(old, new):
    """(thêm, bỏ, đổi bí mật) để ghi vào dòng của bản mới."""
    kinds = [row.kind for row in _changes(old, new) if row.kind != "giong"]
    return kinds.count("them"), kinds.count("bo"), kinds.count("bi-mat")


def rows(old, new):
    """Các dòng khác nhau kèm vài dòng xung quanh. Trả về (danh sách, có bị cắt bớt không)."""
    every = list(_changes(old, new))
    near = set()
    for index, row in enumerate(every):
        if row.kind != "giong":
            near.update(range(max(0, index - CONTEXT), index + CONTEXT + 1))
    shown, before = [], -1
    for index in sorted(near):
        if index >= len(every):
            break
        if index > before + 1:
            shown.append(Row("nhay"))
        shown.append(every[index])
        before = index
    return shown[:MAX_ROWS], len(shown) > MAX_ROWS
