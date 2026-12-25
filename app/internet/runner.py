"""Phần của canh-bao: tới giờ thì tạo lượt đo, giao cho container đo, lấy kết quả về."""

from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import client
from .models import NetSettings, SpeedTest, wait_left

State = SpeedTest.State
LISTING = "may-chu"
# EveSystem tắt đúng giờ đo thì bật lại trong khoảng này vẫn đo bù.
LATE = timedelta(hours=1)
LONGEST = timedelta(minutes=5)
LIST_AGAIN = timedelta(days=7)
NO_BOX = "Container đo không trả lời. Xem: docker compose ps do-toc-do"


def add(now, by=None):
    """Thêm một lượt đo. None là chưa đủ 10 phút từ lượt trước hoặc đang có lượt khác."""
    if wait_left(now):
        return None
    try:
        with transaction.atomic():
            return SpeedTest.objects.create(created_at=now, by=by)
    except IntegrityError:
        return None


def _due(setup, now):
    """Giờ hẹn gần nhất đã tới mà chưa có lượt đo nào."""
    today = timezone.localdate(now)
    starts = [timezone.make_aware(datetime.combine(today, at)) for at in setup.times]
    start = max((at for at in starts if at <= now), default=None)
    if start is None or now - start >= LATE:
        return False
    return not SpeedTest.objects.filter(created_at__gte=start).exists()


def _finish(test, now, state, **values):
    SpeedTest.objects.filter(pk=test.pk).update(state=state, ended_at=now, **values)


def _step(test, setup, now):
    job = f"do-{test.pk}"
    since = test.started_at or test.created_at
    try:
        box = client.state()
        if test.state == State.WAITING:
            if client.measure(job, setup.server):
                SpeedTest.objects.filter(pk=test.pk).update(state=State.RUNNING, started_at=now)
                return
        elif box.get("job") == job and not box.get("busy"):
            if isinstance(value := box.get("value"), dict):
                names = ("down", "up", "ping", "jitter", "server")
                _finish(test, now, State.DONE, **{name: value[name] for name in names})
            else:
                _finish(test, now, State.FAILED, error=str(box.get("error", ""))[:200])
            return
        elif box.get("job") != job:
            _finish(test, now, State.FAILED, error="Container đo vừa khởi động lại, đo lại sau")
            return
        problem = "Đo quá lâu nên đã dừng"
    except client.BoxDown:
        problem = NO_BOX
    if now - since > LONGEST:
        _finish(test, now, State.FAILED, error=problem)


def _refresh_servers(setup, now):
    """Danh sách máy chủ đo để anh chọn, mỗi tuần tải lại một lần."""
    if setup.listed_at and now - setup.listed_at < LIST_AGAIN:
        return
    box = client.state()
    if box.get("job") == LISTING and not box.get("busy"):
        found = box.get("value")
        rows = found if isinstance(found, list) else setup.servers
        # Tải lỗi thì một giờ sau thử lại, không hỏi liên tục.
        at = now if isinstance(found, list) else now - LIST_AGAIN + timedelta(hours=1)
        row, _ = NetSettings.objects.get_or_create(pk=1)
        NetSettings.objects.filter(pk=row.pk).update(servers=rows, listed_at=at)
        return
    client.list_servers(LISTING)


def tick(now):
    setup = NetSettings.load()
    if setup.is_on and _due(setup, now):
        add(now)
    test = SpeedTest.objects.filter(state__in=SpeedTest.BUSY).first()
    if test:
        _step(test, setup, now)
        return
    try:
        _refresh_servers(setup, now)
    except client.BoxDown:
        return
