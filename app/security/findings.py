"""Đưa kết quả kiểm tra vào danh sách phát hiện. Mọi nguồn đều đi qua hàm report()."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import CLOSED, DAYS_TO_FIX, Finding, Level, State


@dataclass
class Seen:
    """Một điểm yếu mà lần kiểm tra này nhìn thấy."""

    key: str
    level: Level
    title: str
    device_id: int | None = None
    place: str = ""
    why: str = ""
    evidence: str = ""
    fix: str = ""
    link: str = ""
    mark: str = ""
    # False khi nguồn chỉ nghi ngờ, ví dụ không biết phiên bản đang chạy có dính lỗ hổng không.
    is_sure: bool = True


SHOWN = ("level", "title", "device_id", "place", "why", "evidence", "fix", "link", "mark")


def _limit(name, value):
    size = Finding._meta.get_field(name.removesuffix("_id")).max_length
    return value[:size] if size and isinstance(value, str) else value


def _again(finding, seen):
    """Trạng thái mới, câu ghi lịch sử khi gặp lại một phát hiện đã có."""
    if finding.state == State.WAITING:
        return State.OPEN, "Kiểm tra lại vẫn còn"
    if finding.state in CLOSED:
        if finding.mark != seen.mark:
            return State.OPEN, "Có dữ kiện mới, mở lại"
        if finding.state == State.FIXED and seen.is_sure:
            return State.OPEN, "Đã ghi là sửa xong nhưng kiểm tra lại vẫn còn, mở lại"
    return finding.state, ""


def report(source, seen: Iterable[Seen], covered, now=None):
    """Ghi kết quả một lần kiểm tra.

    covered: điều kiện lọc những phát hiện mà lần này thật sự kiểm tra được. Thiết bị không
    trả lời thì không đưa vào, để phát hiện của nó không bị coi là đã hết.
    """
    now = now or timezone.now()
    today = timezone.localdate(now)
    seen = {item.key: item for item in seen}
    with transaction.atomic():
        rows = Finding.objects.select_for_update().filter(source=source)
        known = {row.key: row for row in rows.filter(key__in=seen)}
        for key, item in seen.items():
            values = {name: _limit(name, getattr(item, name)) for name in SHOWN}
            finding = known.get(key)
            if finding is None:
                finding = Finding.objects.create(
                    key=key,
                    source=source,
                    due_on=today + timedelta(days=DAYS_TO_FIX[item.level]),
                    first_seen=now,
                    last_seen=now,
                    **values,
                )
                finding.tell("Phát hiện lần đầu", now)
                continue
            state, said = _again(finding, item)
            changed = state != finding.state or any(
                getattr(finding, name) != value for name, value in values.items()
            )
            if state != finding.state:
                finding.state, finding.reason, finding.review_on = state, "", None
                if finding.due_on < today:
                    finding.due_on = today + timedelta(days=DAYS_TO_FIX[item.level])
                finding.tell(said, now)
            for name, value in values.items():
                setattr(finding, name, value)
            finding.last_seen = now
            # Mỗi 10 phút gặp lại một lần thì chỉ ghi giờ, không làm mới Second Brain.
            if changed:
                finding.save()
            else:
                Finding.objects.filter(pk=finding.pk).update(last_seen=now)
        gone = rows.filter(covered, state__in=(State.OPEN, State.ACCEPTED)).exclude(key__in=seen)
        for finding in gone:
            finding.state = State.WAITING
            finding.save()
            finding.tell("Lần kiểm tra mới không còn thấy, chờ anh xác nhận", now)


def reopen_expired(today=None):
    """Chấp nhận rủi ro tới ngày xem lại thì quay về Cần xử lý."""
    today = today or timezone.localdate()
    with transaction.atomic():
        rows = Finding.objects.select_for_update().filter(
            state=State.ACCEPTED, review_on__lte=today
        )
        for finding in rows:
            finding.state, finding.due_on, finding.review_on = State.OPEN, today, None
            finding.reason = ""
            finding.save()
            finding.tell("Tới ngày xem lại, quay về Cần xử lý", timezone.now())
