"""Nội dung một bản kịch bản: kiểm tra lúc soạn, điền giá trị lúc chạy, tính mã băm.

Nội dung là dữ liệu JSON, không phải đoạn mã:
{"name", "summary", "inputs": [{"key", "label", "type", "choices"}],
 "steps": [{"platform", "title", "command", "expect", "value", "undo", "no_undo"}]}
"""

import hashlib
import json
import re
from dataclasses import dataclass

from masking.secrets import find

from . import inputs, rules
from .inputs import BadValue, InputType
from .rules import Level, Platform, Refused

HOLE = re.compile(r"\{([a-z][a-z0-9_]{0,19})\}")
KEY = re.compile(r"[a-z][a-z0-9_]{0,19}")
MAX_INPUTS = 10
MAX_STEPS = 60
# MikroTik chỉ tự hoàn tác được tới 100 thay đổi, đặt trần 50 cho mọi hãng.
MAX_CHANGES = 50

OK, HAS, HAS_NOT = "ok", "has", "has-not"
EXPECT = [
    (OK, "Thiết bị không báo lỗi"),
    (HAS, "Trả lời có chữ, đúng cả từ"),
    (HAS_NOT, "Trả lời không có chữ"),
]


class Problem(Exception):
    """Nội dung chưa dùng được. where: "name", "inputs" hoặc "steps", row đếm từ 0."""

    def __init__(self, message, where="steps", row=None):
        super().__init__(message)
        self.message, self.where, self.row = message, where, row


@dataclass(frozen=True)
class Line:
    """Một bước đã điền giá trị, đúng từng chữ sẽ gửi tới thiết bị."""

    title: str
    command: str
    expect: str
    value: str
    undo: str
    no_undo: str
    level: Level


def digest(content):
    text = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def fill(text, values):
    """Thay {tên} bằng giá trị, chỉ một lượt: {tên} nằm trong giá trị không được thay tiếp."""

    def value(found):
        if found[1] not in values:
            raise Refused(f"Ô {{{found[1]}}} chưa khai báo ở phần Ô nhập")
        return values[found[1]]

    return HOLE.sub(value, text)


def _check_inputs(fields):
    if len(fields) > MAX_INPUTS:
        raise Problem(f"Mỗi kịch bản có tối đa {MAX_INPUTS} ô nhập", "inputs")
    seen = set()
    for row, field in enumerate(fields):
        if not KEY.fullmatch(field["key"]):
            raise Problem(
                "Tên ô chỉ gồm chữ thường không dấu, số, bắt đầu bằng chữ. Ví dụ: ip", "inputs", row
            )
        if field["key"] in seen:
            raise Problem(f"Có hai ô cùng tên {field['key']}", "inputs", row)
        seen.add(field["key"])
        if not field["label"]:
            raise Problem("Ghi câu hỏi hiện cho người chạy", "inputs", row)
        if field["type"] not in InputType.values:
            raise Problem("Chọn kiểu của ô", "inputs", row)
        if field["type"] == InputType.CHOICE:
            if not 2 <= len(field["choices"]) <= 20:
                raise Problem("Ghi từ 2 tới 20 lựa chọn, cách nhau bằng dấu phẩy", "inputs", row)
            if bad := [c for c in field["choices"] if not inputs.CHOICE.fullmatch(c)]:
                raise Problem(
                    f"Lựa chọn {bad[0]} chỉ được gồm chữ không dấu, số, . _ / -", "inputs", row
                )
        elif field["choices"]:
            raise Problem("Kiểu này không có danh sách lựa chọn", "inputs", row)


def _choices_of(content, platform):
    """Mọi bộ giá trị cần thử lúc soạn: giá trị mẫu, thêm từng lựa chọn của các ô chọn."""
    base = {field["key"]: inputs.sample(field, platform) for field in content["inputs"]}
    yield base
    for field in content["inputs"]:
        for choice in field["choices"][1:]:
            yield base | {field["key"]: choice}


def step_level(content, step):
    """Mức của một bước, cùng số thay đổi. Thử cả lệnh chạy, lệnh hoàn tác với mọi lựa chọn."""
    level, changes = Level.READ, 0
    for values in _choices_of(content, step["platform"]):
        found = rules.check(step["platform"], fill(step["command"], values))
        if found.level == Level.CHANGE:
            level = Level.CHANGE
        changes = max(changes, found.changes)
        fill(step["value"], values)
        if step["undo"]:
            try:
                rules.check(step["platform"], fill(step["undo"], values))
            except Refused as problem:
                raise Refused(f"Lệnh hoàn tác, {problem.message}", problem.line) from None
    return level, changes


def check(content):
    """Kiểm tra toàn bộ nội dung. Trả về mức của kịch bản, chưa đạt thì raise Problem."""
    if not content["name"]:
        raise Problem("Nhập tên kịch bản", "name")
    _check_inputs(content["inputs"])
    steps = content["steps"]
    if not steps:
        raise Problem("Ghi ít nhất một bước")
    if len(steps) > MAX_STEPS:
        raise Problem(f"Mỗi kịch bản có tối đa {MAX_STEPS} bước")
    level, changes = Level.READ, {}
    for row, step in enumerate(steps):
        if step["platform"] not in Platform.values:
            raise Problem("Chọn hãng", row=row)
        if not step["title"]:
            raise Problem("Ghi bước này làm gì", row=row)
        try:
            found, count = step_level(content, step)
        except Refused as problem:
            line = f"Dòng {problem.line}: " if "\n" in step["command"] else ""
            raise Problem(line + problem.message, row=row) from None
        if step["expect"] not in dict(EXPECT):
            raise Problem("Chọn điều kiện đạt", row=row)
        if (step["expect"] == OK) == bool(step["value"]):
            raise Problem(
                "Điều kiện này không cần ghi chữ" if step["value"] else "Ghi chữ cần tìm", row=row
            )
        if found == Level.CHANGE:
            level = Level.CHANGE
            if bool(step["undo"]) == bool(step["no_undo"]):
                raise Problem(
                    "Ghi lệnh hoàn tác, hoặc ghi vì sao không hoàn tác được, chỉ một trong hai",
                    row=row,
                )
        elif step["undo"] or step["no_undo"]:
            raise Problem("Bước chỉ đọc không cần hoàn tác", row=row)
        changes[step["platform"]] = changes.get(step["platform"], 0) + count
        if changes[step["platform"]] > MAX_CHANGES:
            raise Problem(f"Quá {MAX_CHANGES} thay đổi cho một thiết bị", row=row)
    _check_unused(content)
    _check_secrets(content)
    return level


def _check_unused(content):
    text = "\n".join(s["command"] + "\n" + s["undo"] + "\n" + s["value"] for s in content["steps"])
    used = set(HOLE.findall(text))
    for row, field in enumerate(content["inputs"]):
        if field["key"] not in used:
            raise Problem(f"Chưa bước nào dùng ô {{{field['key']}}}", "inputs", row)


def _check_secrets(content):
    if find(f"{content['name']}\n{content['summary']}"):
        raise Problem("Có vẻ có mật khẩu trong tên hoặc mô tả, bỏ ra rồi lưu lại", "name")
    for row, step in enumerate(content["steps"]):
        if find("\n".join(str(value) for value in step.values())):
            raise Problem("Có vẻ có mật khẩu trong bước này, bỏ ra rồi lưu lại", row=row)


def platforms(content):
    """Các hãng kịch bản này dùng được, đúng thứ tự khai báo."""
    used = {step["platform"] for step in content["steps"]}
    return [platform for platform in Platform if platform in used]


def clean_values(content, raw):
    """Giá trị người dùng nhập. Trả về (giá trị đúng, lỗi theo tên ô)."""
    values, errors = {}, {}
    for field in content["inputs"]:
        try:
            values[field["key"]] = inputs.clean(
                field["type"], raw.get(field["key"], ""), field["choices"]
            )
        except BadValue as problem:
            errors[field["key"]] = str(problem)
    return values, errors


def build(content, platform, values):
    """Đúng những lệnh sẽ gửi tới một thiết bị. Mọi giá trị, mọi lệnh đều được kiểm tra lại."""
    values, errors = clean_values(content, values)
    if errors:
        raise Refused(next(iter(errors.values())))
    samples = {field["key"]: inputs.sample(field, platform) for field in content["inputs"]}
    samples |= {f["key"]: values[f["key"]] for f in content["inputs"] if f["choices"]}
    lines = []
    for step in content["steps"]:
        if step["platform"] != platform:
            continue
        written = {}
        for name in ("command", "undo"):
            text = fill(step[name], values)
            if not text:
                written[name] = ""
                continue
            found = rules.check(platform, text)
            # Giá trị thật phải cho ra đúng loại lệnh đã duyệt, không biến thành lệnh khác.
            if found != rules.check(platform, fill(step[name], samples)):
                raise Refused("Giá trị vừa nhập làm đổi nghĩa của lệnh")
            written[name] = text
            if name == "command":
                level = found.level
        lines.append(
            Line(
                step["title"],
                written["command"],
                step["expect"],
                fill(step["value"], values),
                written["undo"],
                step["no_undo"],
                level,
            )
        )
    if not lines:
        raise Refused("Kịch bản này không có bước cho hãng đó")
    return lines
