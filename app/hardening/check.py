"""Chạy các quy tắc trên một bản cấu hình rồi ghi kết quả.

Chỉ nơi có khoá mở file cấu hình (container doc-cau-hinh, cong) gọi được. Trang web chỉ thấy kết quả
với bằng chứng đã che bí mật.
"""

import logging

from django.db.models import Q
from django.utils import timezone

from configs import compare, devices
from security.findings import Seen, report
from security.models import Source

from .models import Check, State
from .rules import BOOK
from .rules.base import NotUsed, Unknown

log = logging.getLogger("eve.hardening")
SHOWN = 8


def _state(rule, conf):
    try:
        hits = list(dict.fromkeys(rule.check(conf)))
    except NotUsed:
        return State.NOT_USED, []
    except Unknown as reason:
        return State.UNKNOWN, [str(reason)]
    except Exception as error:
        # Cấu hình viết kiểu lạ làm hỏng một quy tắc thì các quy tắc khác vẫn chạy.
        # Không ghi nội dung lỗi vì có thể kèm chữ trong file cấu hình.
        log.error("Quy tắc %s hỏng (%s)", rule.code, type(error).__name__)
        return State.UNKNOWN, ["EveSystem không đọc hiểu được đoạn cấu hình này"]
    return (State.BAD, hits) if hits else (State.GOOD, [])


def run(platform, text):
    """{mã: {"state", "notes"}}, bằng chứng đã che."""
    read, rules, _ = BOOK[platform]
    text = devices.comparable(platform, text)
    conf, masked, results = read(text), None, {}
    for rule in rules:
        state, hits = _state(rule, conf)
        notes = []
        for hit in hits[:SHOWN]:
            if isinstance(hit, int):
                masked = masked or compare.masked_lines(text)
                hit = f"Dòng {hit}: {masked[hit - 1].strip()[:200]}"
            notes.append(hit)
        if len(hits) > SHOWN:
            notes.append(f"Còn {len(hits) - SHOWN} chỗ nữa")
        results[rule.code] = {"state": state, "notes": notes}
    return results


def key_of(device_id, code):
    return f"config:{device_id}:{code}"


def save(device, platform, rules, results, *, user=None, now=None):
    """Ghi bảng kết quả, đưa mục chưa đạt vào danh sách phát hiện."""
    now = now or timezone.now()
    Check.objects.update_or_create(
        device=device,
        defaults={"platform": platform, "results": results, "checked_at": now, "user": user},
    )
    seen = [
        Seen(
            key=key_of(device.pk, rule.code),
            level=rule.level,
            title=rule.title,
            device_id=device.pk,
            why=rule.why,
            evidence="\n".join(results[rule.code]["notes"]),
            fix=rule.fix,
            link=rule.link,
        )
        for rule in rules
        if results.get(rule.code, {}).get("state") == State.BAD
    ]
    # Mục chưa rõ thì phát hiện cũ của nó giữ nguyên, không coi là đã hết.
    known = [
        key_of(device.pk, code) for code, row in results.items() if row["state"] != State.UNKNOWN
    ]
    # Đổi loại thiết bị thì phát hiện theo loại cũ không còn ai kiểm tra lại.
    stale = Q(device=device) & ~Q(key__in=[key_of(device.pk, code) for code in results])
    report(Source.CONFIG, seen, Q(key__in=known) | stale, now)


def check(device, platform, text, now=None):
    """Lỗi ở đây không được làm hỏng việc lưu cấu hình."""
    if platform not in BOOK:
        return
    try:
        save(device, platform, BOOK[platform][1], run(platform, text), now=now)
    except Exception as error:
        log.error(
            "Không kiểm tra được cấu hình thiết bị số %s (%s)", device.pk, type(error).__name__
        )
