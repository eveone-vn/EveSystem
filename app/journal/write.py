"""Ghi nhật ký thay đổi mỗi khi cấu hình đọc được khác bản trước, hoặc thiết bị báo có người sửa.

Chạy trong doc-cau-hinh (có khoá mở file cấu hình), theo-doi (chỉ khi thiết bị không backup được).
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from configs import compare, devices, files
from configs.models import ConfigCopy
from connect.models import Session
from rollback.models import Rollback
from runs.models import Target

from .models import Entry, Seen
from .signals import config_changed

log = logging.getLogger("eve.journal")
How, Kind = Entry.How, Seen.Kind
# Cùng một người sửa tiếp trong khoảng này thì vẫn là một lần thay đổi.
MERGE = timedelta(minutes=15)
# Hãng không báo từng lệnh thì tìm người đã đăng nhập trong khoảng này.
LOGGED_IN = timedelta(hours=12)
# Đăng nhập của chính EveSystem báo sớm, báo trễ vài giây so với lúc ghi trong cơ sở dữ liệu.
SLACK = timedelta(seconds=15)
MOST_ROWS = 400
MOST_SEARCH = 60_000
SAME_TEXT = "Thiết bị báo có sửa, file cấu hình không đổi"


def _text(copy):
    return devices.comparable(copy.platform, files.read(copy).decode("utf-8", "replace"))


def difference(before, after):
    """(các dòng khác nhau đã che bí mật, có bị cắt không)."""
    if before is None or after is None or before == after:
        return [], False
    if not (before.is_text and after.is_text):
        return [], False
    try:
        texts = _text(before), _text(after)
    except files.FileBroken:
        log.error("Không đọc được bản cấu hình của thiết bị số %s", after.device_id)
        return [], True
    if compare.is_too_big(*texts):
        return [], True
    rows, is_cut = compare.rows(*texts)
    return [[r.kind, r.number, r.text] for r in rows[:MOST_ROWS]], is_cut or len(rows) > MOST_ROWS


def _summary(rows):
    kinds = [row[0] for row in rows]
    parts = [
        f"{word} {count} {unit}"
        for word, count, unit in (
            ("thêm", kinds.count("them"), "dòng"),
            ("bỏ", kinds.count("bo"), "dòng"),
            ("đổi", kinds.count("bi-mat"), "bí mật"),
        )
        if count
    ]
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def _tell_what(entry, rows, is_cut):
    """Chữ tóm tắt, chữ để tìm."""
    if entry.after_id is None:
        entry.what = "Thiết bị báo có sửa, chưa lấy được bản sau khi sửa"
    elif entry.before_id == entry.after_id:
        entry.what = SAME_TEXT
    elif rows:
        entry.what = _summary(rows)
    elif is_cut:
        entry.what = "File lớn, tải hai bản về để so sánh"
    else:
        entry.what = "Đã về như cũ"
    lines = [text for kind, _, text in rows if kind in ("them", "bo", "bi-mat")]
    lines += entry.seen.filter(kind=Kind.EDIT).values_list("text", flat=True)[:MOST_ROWS]
    entry.rows, entry.is_cut = rows, is_cut
    entry.search = "\n".join([entry.who, *lines])[:MOST_SEARCH]


def _logged_in(device, since, now):
    """Những người đã vào mà chưa ra lúc bắt đầu có thay đổi, mới nhất trước."""
    rows = device.seen.filter(is_own=False, at__lte=now, at__gte=min(since, now) - LOGGED_IN)
    found, gone = {}, set()
    for row in rows.exclude(kind=Kind.EDIT).order_by("-at", "-id")[:200]:
        if row.kind == Kind.LOGOUT:
            if row.at < since:
                gone.add(row.username)
        elif row.username not in gone:
            found.setdefault((row.username, row.address), row)
    return list(found.values())[:5]


def _source(device, since, now, session, edits):
    """(cách sửa, thứ đã sửa: Session, Target hoặc Rollback, các dòng syslog cho biết ai sửa)."""
    during = Q(ended_at=None) | Q(ended_at__gte=since)
    # Đã báo từng lệnh sửa thì tin theo đó. Hãng không ghi tên thì xem ai đang đăng nhập.
    if any(not row.is_own for row in edits):
        if any(row.username for row in edits):
            return How.DIRECT, None, edits
        return How.DIRECT, None, [*edits, *_logged_in(device, since, now)]
    backs = Rollback.objects.filter(during, device=device, before__isnull=False)
    if back := backs.filter(started_at__lte=now).select_related("copy").first():
        return How.BACK, back, edits
    targets = Target.objects.filter(during, device=device, before__isnull=False)
    if target := targets.filter(started_at__lte=now).select_related("run").last():
        return How.RUN, target, edits
    if session is None:
        # Dòng báo sửa của chính phiên đó có khi tới sau lúc phiên đã đóng vài giây.
        late = Q(ended_at__gte=since - SLACK) if edits else Q()
        # Phiên chưa vào được thiết bị, ví dụ còn chờ backup, thì không thể là nơi đã sửa.
        entered = Session.objects.filter(during | late, device=device, entered_at__lte=now)
        session = entered.order_by("-entered_at").first()
    if session:
        return How.SESSION, session, edits
    logins = _logged_in(device, since, now)
    is_known = logins or any(row.username for row in edits)
    return (How.DIRECT if is_known else How.UNKNOWN), None, [*edits, *logins]


def _reason(change, source):
    """(lý do, ai ghi) khi đã khai trước lúc sửa. Kiểm tra định kỳ thì không phải lý do để sửa."""
    if change:
        return f"Phiếu {change}", change.performer
    if isinstance(source, Target):
        return f"Chạy kịch bản {source.run}", source.run.user
    if isinstance(source, Rollback):
        return str(source), source.user
    session = source
    if session and session.reason != Session.Reason.ROUTINE:
        text = session.emergency or session.reason_text or (session.task and session.task.title)
        return text or "", session.user if text else None
    return "", None


def _join(old, new):
    return [value for value in dict.fromkeys([*old, *new]) if value]


NOWHERE = (None, None, None)


def _origin(entry):
    return entry.session_id, entry.target_id, entry.rollback_id


def _follows(last, entry):
    """Vẫn là lần thay đổi trước: người đó sửa tiếp, hoặc giờ mới lấy được bản sau khi sửa."""
    if last is None:
        return False
    if last.after_id is None and entry.after_id:
        return last.before_id == entry.before_id
    if last.after_id != entry.before_id and entry.after_id:
        return False
    if (last.after_id is None) != (entry.after_id is None):
        return False
    if entry.ended_at - last.ended_at > MERGE:
        return False
    if _origin(entry) != NOWHERE:
        return _origin(last) == _origin(entry)
    # Đã ghi lý do xong thì lần sửa sau là chuyện khác.
    if last.reason or _origin(last) != NOWHERE:
        return False
    return not last.usernames or set(entry.usernames) <= set(last.usernames)


def _merge(last, entry):
    if last.how == How.UNKNOWN:
        last.how, last.user = entry.how, entry.user
        last.session, last.target = entry.session, entry.target
        last.rollback = entry.rollback
    last.ended_at = max(last.ended_at, entry.ended_at)
    last.after = entry.after or last.after
    last.before = last.before or entry.before
    last.usernames = _join(last.usernames, entry.usernames)
    last.addresses = _join(last.addresses, entry.addresses)
    last.via = ", ".join(_join(last.via.split(", "), entry.via.split(", ")))[:100]
    last.change = last.change or entry.change
    if not last.reason:
        last.reason, last.reason_by = entry.reason, entry.reason_by
        last.reason_at = entry.reason_at
    return last


@transaction.atomic
def add(device, before, after, *, edits=(), session=None, change=None, since=None, now=None):
    """Thêm một lần thay đổi, hoặc nối vào lần vừa rồi. Trả về lần đó."""
    now, edits = now or timezone.now(), list(edits)
    type(device).objects.select_for_update().get(pk=device.pk)
    since = since or min([now, *(row.at for row in edits)])
    how, source, rows = _source(device, since, now, session, edits)
    session = source if isinstance(source, Session) else None
    target = source if isinstance(source, Target) else None
    back = source if isinstance(source, Rollback) else None
    if change is None:
        change = (target and target.run.change) or (session and session.change)
    reason, reason_by = _reason(change, source)
    names = [row.username for row in rows]
    # Phiên, kịch bản của EveSystem thì biết chắc tài khoản, không cần đợi syslog.
    names = names or ([session.username] if session else [])
    times = [row.at for row in rows if row.kind == Kind.EDIT] or [now]
    entry = Entry(
        device=device,
        began_at=min(times),
        ended_at=max(times),
        how=how,
        user=target.run.user if target else source and source.user,
        usernames=_join([], names),
        addresses=_join([], [row.address for row in rows if not row.is_own]),
        via=", ".join(_join([], [row.via for row in rows if not row.is_own]))[:100],
        session=session,
        target=target,
        rollback=back,
        change=change,
        before=before,
        after=after,
        reason=reason[:1000],
        reason_by=reason_by if reason else None,
        reason_at=now if reason else None,
    )
    last = device.edits.select_for_update().order_by("-ended_at", "-id").first()
    if _follows(last, entry):
        entry = _merge(last, entry)
    entry.save()
    known = {row.pk for row in (*rows, *edits)}
    Seen.objects.filter(pk__in=known, entry=None).update(entry=entry)
    _tell_what(entry, *difference(entry.before, entry.after))
    entry.save()
    is_changed = entry.after_id is None or entry.before_id != entry.after_id
    if is_changed and not entry.reason and entry.told_at is None:
        entry.told_at = now
        entry.save(update_fields=["told_at"])
        config_changed.send(sender=Entry, entry=entry)
    return entry


def after_read(run, copy, is_new, now=None):
    """doc-cau-hinh gọi sau mỗi lần đọc cấu hình đạt."""
    now, device = now or timezone.now(), run.device
    edits = device.seen.filter(kind=Kind.EDIT, entry=None)
    # Backup trước khi mở phiên mà thấy khác thì không phải do phiên này.
    session = run.session if run.why == run.Why.AFTER else None
    if copy.is_first and is_new:
        return None
    if is_new:
        before = device.configs.filter(taken_at__lt=copy.taken_at).first()
        since, edits = before.last_seen if before else None, edits.filter(at__lte=now)
        change = copy.change
    else:
        # Việc sửa sau khi bắt đầu đọc có thể chưa nằm trong bản này, để lần đọc sau xét.
        before, since, change = copy, None, None
        edits = edits.filter(at__lt=run.asked_at)
        last = device.edits.order_by("-ended_at", "-id").first()
        is_open = last and last.after_id is None and last.before_id == copy.pk
        if not is_open and not edits.exists():
            return None
    return add(
        device,
        before,
        copy,
        edits=edits,
        session=session,
        change=change,
        since=since,
        now=now,
    )


@transaction.atomic
def explain(entry, reason, user):
    """Ghi lý do. Các bản cấu hình của lần này coi như đã xem."""
    now = timezone.now()
    entry.reason, entry.reason_by, entry.reason_at = reason, user, now
    entry.save(update_fields=["reason", "reason_by", "reason_at"])
    if entry.before and entry.after:
        copies = ConfigCopy.objects.unexplained().filter(
            device=entry.device,
            taken_at__gt=entry.before.taken_at,
            taken_at__lte=entry.after.taken_at,
        )
        copies.update(reviewed_at=now, reviewed_by=user)
