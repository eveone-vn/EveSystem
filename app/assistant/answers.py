"""Đọc câu trả lời theo khuôn cố định. Sai khuôn thì bỏ, không cố đoán ý AI.

AI chỉ đưa được chữ vào đây. Kịch bản phải có thật, đã duyệt, giá trị phải đúng kiểu
thì mới hiện nút mở. Chạy lệnh vẫn phải do anh duyệt ở trang Chạy lệnh.
"""

import json
import re

from diagram import advice, graphs
from inventory.models import Site
from masking.mask import Masker
from monitor import tuning
from playbooks import content as contents
from playbooks.inputs import InputType
from playbooks.rules import tidy

from . import picks
from .gather import usable_playbooks
from .models import AiCard, Job

MOST_POINTS = 8
# Con số, phiên bản, mã lỗi, mã CVE: từ nào có chữ số.
NUMBER = re.compile(r"[\w.:/+-]*\d[\w.:/+-]*")


class BadAnswer(Exception):
    pass


def parse(text):
    start, end = text.find("{"), text.rfind("}")
    try:
        value = json.loads(text[start : end + 1]) if 0 <= start < end else None
    except (ValueError, RecursionError):
        value = None
    if not isinstance(value, dict):
        raise BadAnswer
    return value


def _text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise BadAnswer
    return value.replace("\0", "").strip()


def numbers(text):
    """Dấu câu dính ở cuối, chữ hoa thường không tính là khác."""
    return {found.strip(".:/+-_").casefold() for found in NUMBER.findall(text)}


def _translate(ask, value, reveal):
    points = value.get("tom_tat")
    if not isinstance(points, list) or not 1 <= len(points) <= MOST_POINTS:
        raise BadAnswer
    points = [_text(point, 1000) for point in points]
    text = _text(value.get("ban_dich"), 60_000)
    if not text or not all(points):
        raise BadAnswer
    # So trên bản đã che, nhãn cũng phải còn nguyên.
    before, after = numbers(ask.masked_data), numbers(text)
    return {
        "points": [reveal(point) for point in points],
        "text": reveal(text),
        "missing": sorted(reveal_number(ask, n) for n in before - after)[:20],
        "added": sorted(
            reveal_number(ask, n) for n in (after | numbers(" ".join(points))) - before
        )[:20],
    }


def reveal_number(ask, number):
    return ask.labels.get(number.upper(), number)


def _suggest(ask, value, reveal):
    result = {"why": reveal(_text(value.get("giai_thich"), 4000)), "playbook": None}
    pk = value.get("kich_ban")
    if pk is None:
        return result
    version = usable_playbooks().get(pk) if type(pk) is int else None
    if version is None:
        raise BadAnswer
    raw = value.get("gia_tri") or {}
    if not isinstance(raw, dict):
        raise BadAnswer
    raw = {key: reveal(text) for key, text in raw.items() if isinstance(text, str)}
    values, _ = contents.clean_values(version.content, raw)
    names = {field["key"]: field["label"] for field in version.content["inputs"]}
    return result | {
        "playbook": pk,
        "name": version.content["name"],
        "level": version.level,
        "values": values,
        "filled": [[names[key], text] for key, text in values.items()],
        "empty": [label for key, label in names.items() if key not in values],
    }


def _one_line(value, limit):
    return " ".join(_text(value, limit).split())


def _input(field, reveal):
    if not isinstance(field, dict):
        raise BadAnswer
    kind = field.get("type")
    choices = field.get("choices") or []
    if kind not in InputType.values or not isinstance(choices, list):
        raise BadAnswer
    return {
        "key": _one_line(field.get("key"), 40),
        "label": reveal(_one_line(field.get("label"), 300)),
        "type": kind,
        "choices": [_one_line(choice, 100) for choice in choices]
        if kind == InputType.CHOICE
        else [],
    }


def _step(step, platform, reveal):
    if not isinstance(step, dict):
        raise BadAnswer
    expect = step.get("expect") or contents.OK
    if expect not in (contents.OK, contents.HAS, contents.HAS_NOT):
        raise BadAnswer
    return {
        "platform": platform,
        "title": reveal(_one_line(step.get("title"), 300)),
        "command": reveal(tidy(_text(step.get("command"), 5000))),
        "expect": expect,
        "value": "" if expect == contents.OK else reveal(_one_line(step.get("value"), 300)),
        "undo": reveal(tidy(_text(step.get("undo") or "", 5000))),
        "no_undo": reveal(_one_line(step.get("no_undo") or "", 300)),
    }


def _draft(ask, value, reveal):
    found = value.get("kich_ban")
    if not isinstance(found, dict):
        raise BadAnswer
    inputs, steps = found.get("inputs") or [], found.get("steps")
    if not isinstance(inputs, list) or not isinstance(steps, list) or not steps:
        raise BadAnswer
    if len(inputs) > contents.MAX_INPUTS or len(steps) > contents.MAX_STEPS:
        raise BadAnswer
    content = {
        "name": reveal(_one_line(found.get("name"), 150)),
        "summary": reveal(_one_line(found.get("summary") or "", 300)),
        "inputs": [_input(field, reveal) for field in inputs],
        "steps": [_step(step, ask.platform, reveal) for step in steps],
    }
    result = {"note": reveal(_text(value.get("ghi_chu") or "", 2000)), "content": content}
    try:
        return result | {"level": contents.check(content), "problem": ""}
    except contents.Problem as problem:
        # Vẫn mở ra sửa được, trang soạn không cho lưu tới khi đạt quy tắc.
        where = (
            ""
            if problem.row is None
            else f"{'Ô nhập' if problem.where == 'inputs' else 'Bước'} {problem.row + 1}: "
        )
        return result | {"level": "", "problem": where + problem.message}


def _layout(ask, value, reveal):
    raws, site = value.get("goi_y"), Site.objects.filter(pk=ask.origin_id).first()
    if not isinstance(raws, list) or site is None:
        raise BadAnswer
    items, dropped = advice.read(
        graphs.network(site), raws, lambda raw: reveal(_one_line(raw.get("ly_do"), 1500))
    )
    note = reveal(_text(value.get("nhan_xet"), 3000))
    return {"note": note, "items": items, "dropped": dropped}


def _pace(ask, value, reveal):
    raws = value.get("goi_y")
    if not isinstance(raws, list):
        raise BadAnswer
    items, dropped = tuning.read(
        tuning.asked_in(ask.data), raws, lambda raw: reveal(_one_line(raw.get("ly_do"), 1500))
    )
    note = reveal(_text(value.get("nhan_xet"), 3000))
    return {"note": note, "items": items, "dropped": dropped}


BRIEF_PARTS = {
    "what": "dien_bien",
    "impact": "anh_huong",
    "cause": "nguyen_nhan",
    "fix": "xu_ly",
    "prevent": "phong_ngua",
}


def _brief(ask, value, reveal):
    result = {name: reveal(_text(value.get(key), 3000)) for name, key in BRIEF_PARTS.items()}
    if not result["what"]:
        raise BadAnswer
    # Đổi nhãn về tên thật có thể dài hơn ô nhập.
    return {name: text[:4000] for name, text in result.items()}


def _pick(ask, value, reveal):
    card = AiCard.objects.filter(way=ask.origin_id).first()
    return picks.read(value, card.model_names if card else [])


_READERS = {
    Job.TRANSLATE: _translate,
    Job.SUGGEST: _suggest,
    Job.DRAFT: _draft,
    Job.LAYOUT: _layout,
    Job.PACE: _pace,
    Job.PICK: _pick,
    Job.BRIEF: _brief,
}


def read(ask):
    """Phần đọc ra từ câu trả lời, đã đổi nhãn về tên thật. Việc trả lời bằng chữ thì rỗng."""
    if not ask.answer.strip():
        raise BadAnswer
    if ask.job not in _READERS:
        return {}
    return _READERS[ask.job](ask, parse(ask.answer), Masker(labels=ask.labels).reveal)
