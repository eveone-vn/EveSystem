"""Số liệu gửi xuống màn hình giám sát, 5 giây một lần.

Mỗi khối vẽ sẵn thành HTML rồi cất trong bảng Block, nên mở 1 hay 20 màn hình thì Prometheus
cũng chỉ bị hỏi như nhau. Lúc nào cũng chỉ một yêu cầu được tính lại, yêu cầu khác lấy bản đã cất.
"""

import json
import logging
from contextlib import suppress
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils import timezone

from alerts import advice
from alerts.models import TOLD_ONCE
from alerts.quiet import unclaimed
from eve import VERSION
from monitor import desk
from monitor.prometheus import PrometheusDown
from shifts.models import on_duty

from .blocks import WITHOUT_METRICS, Source, render
from .hide import hide_addresses
from .layout import KINDS, PRESETS
from .models import Block, Screen

log = logging.getLogger("eve.wall")

EVERY = 5
# Máy chủ dừng giữa chừng thì sau chừng này yêu cầu khác được tính tiếp.
LEASE = timedelta(seconds=30)
STALE = timedelta(seconds=20)
# Bộ thu thập đọc 30 giây một lần, lâu hơn mức này là đã ngừng đọc.
OLDEST = 180
KEEP = timedelta(days=1)
# Sự cố đã xảy ra xong, không ai phải nhận, thì hộp chỉ hiện một lúc.
ONCE = timedelta(seconds=60)
SHOWN = 6


def screen_of(number):
    """Màn hình chưa ai sửa thì dùng mẫu sẵn: 1 là Điều hành, 2 là Hạ tầng, backup."""
    first = {"layout": PRESETS[number - 1][2]}
    return Screen.objects.select_related("site").get_or_create(number=number, defaults=first)[0]


def is_between(start, end, now=None):
    """Đang trong khoảng giờ không, kể cả khoảng qua nửa đêm. Hai đầu bằng nhau là cả ngày."""
    at = timezone.localtime(now).time()
    if start == end:
        return True
    return start <= at < end if start < end else at >= start or at < end


# Cất, lấy bản vẽ sẵn


def _save(key, html, now):
    Block.objects.update_or_create(key=key, defaults={"html": html, "made_at": now})


def _take_turn(site_key, now):
    """Giành lượt tính. Một câu UPDATE có điều kiện nên hai yêu cầu không cùng thắng."""
    key = f"luot:{site_key}"
    if Block.objects.filter(key=key, made_at__lt=now - LEASE).update(made_at=now):
        return key
    with suppress(IntegrityError), transaction.atomic():
        if not Block.objects.filter(key=key).exists():
            Block.objects.create(key=key, made_at=now)
            return key
    return ""


def _is_due(row, every, now):
    # Trừ nửa giây để nhịp hỏi 5 giây không bị lệch thành 10 giây.
    return row is None or now - row.made_at >= timedelta(seconds=every - 0.5)


def _refresh(screen, wanted, found, now):
    source, site_key = Source(screen.site), screen.site_id or 0
    alerts, numbers = f"tin:{site_key}", "so-lieu"
    if _is_due(found.get(alerts), EVERY, now):
        _save(alerts, json.dumps(_alerts(source, now)), now)
    is_down = False
    if _is_due(found.get(numbers), EVERY, now):
        try:
            seconds = desk.age()
            if seconds is not None and seconds < OLDEST:
                _save(numbers, "", now)
        except PrometheusDown:
            is_down = True
    for key, row in wanted.items():
        kind = KINDS[row["id"]]
        if not _is_due(found.get(key), kind.every, now):
            continue
        if is_down and kind.key not in WITHOUT_METRICS:
            continue
        try:
            _save(key, render(source, kind.key, row["w"], row["h"]), now)
        except PrometheusDown:
            # Các khối sau cũng sẽ phải chờ rồi hỏng, nên bỏ qua hết. Bản cũ vẫn còn trên màn hình.
            is_down = is_down or kind.key not in WITHOUT_METRICS
        except Exception:
            # Một khối hỏng không được làm trống cả màn hình.
            log.exception("Khối %s bị lỗi", kind.key)
    Block.objects.filter(made_at__lt=now - KEEP).exclude(key=numbers).delete()


def _alerts(source, now):
    rows = source.desk.incidents
    popped = [
        row
        for row in unclaimed(rows)
        if row.needs_ack or (row.kind in TOLD_ONCE and now - row.started_at < ONCE)
    ]
    chosen = popped[0] if popped else rows[0] if rows else None
    context = {"rows": rows[:SHOWN], "more": len(rows) - SHOWN, "count": len(rows)}
    if chosen:
        steps, facts = advice.steps(chosen), advice.facts(chosen)
        context |= {"chosen": chosen, "waiting": len(popped), "steps": steps, "facts": facts}
    return {
        "html": hide_addresses(render_to_string("wall/alerts.html", context)),
        "new": [row.pk for row in popped],
        "loud": [row.pk for row in popped if row.is_critical],
        "open": len(rows),
        "critical": sum(row.is_critical for row in rows),
    }


# Ghép thành một câu trả lời


def read(number):
    """Mọi thứ một màn hình cần để vẽ."""
    screen, now = screen_of(number), timezone.now()
    site_key = screen.site_id or 0
    wanted = {f"{row['id']}:{row['w']}x{row['h']}:{site_key}": row for row in screen.layout}
    alerts, numbers = f"tin:{site_key}", "so-lieu"

    def load():
        return Block.objects.in_bulk([*wanted, alerts, numbers])

    found = load()
    due = [_is_due(found.get(key), KINDS[row["id"]].every, now) for key, row in wanted.items()]
    if any(due) or any(_is_due(found.get(key), EVERY, now) for key in (alerts, numbers)):
        turn = _take_turn(site_key, now)
        if turn:
            try:
                _refresh(screen, wanted, load(), now)
            finally:
                Block.objects.filter(key=turn).delete()
            found = load()
    read_at = found[numbers].made_at if numbers in found else None
    duty = on_duty()
    return {
        "version": VERSION,
        "now": timezone.now().isoformat(),
        "title": screen.title,
        "site": screen.site.name if screen.site else "",
        "layout": screen.layout,
        "blocks": {
            row["id"]: found[key].html if key in found else "" for key, row in wanted.items()
        },
        "read": f"{timezone.localtime(read_at):%H:%M:%S %d/%m}" if read_at else "",
        "stale": read_at is None or timezone.now() - read_at > STALE,
        "duty": duty.receiver.get_full_name() or duty.receiver.get_username() if duty else "",
        "alerts": json.loads(found[alerts].html) if alerts in found else None,
        "sound": screen.has_sound and is_between(screen.sound_from, screen.sound_to),
        "dim": screen.is_dim and is_between(screen.dim_from, screen.dim_to),
        "robot": screen.has_robot,
    }
