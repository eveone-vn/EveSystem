"""Nghe nhật ký tập trung: có người đăng nhập thẳng vào thiết bị thì backup, sửa xong backup lại.

Chạy trong container theo-doi, chỉ hỏi kho nhật ký, ghi yêu cầu vào cơ sở dữ liệu. Việc đọc thiết bị
do doc-cau-hinh làm. Syslog không có xác thực, một dòng giả nhiều nhất làm EveSystem backup thêm.
"""

import hashlib
import logging
from collections import defaultdict
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from configs.models import ConfigRun
from configs.runner import accounts, ask
from connect.forms import guess_platform
from connect.models import DeviceAccount, Session
from inventory.models import Device
from ipam.models import IpAddress
from logs import store
from rollback.models import Rollback
from runs.models import Target

from . import alarm, parse, write
from .models import Ear, Mark, Seen
from .signals import devices_silent

log = logging.getLogger("eve.journal")
Kind, Why, State = Seen.Kind, ConfigRun.Why, Ear.State
TICK = timedelta(seconds=2)
# Kho cần một, hai giây mới tìm ra dòng vừa nhận, nên mỗi lượt đọc chồng lên lượt trước.
OVERLAP = timedelta(seconds=20)
CATCH_UP = timedelta(hours=24)
MOST = 2000
# Hai lần backup vì có người đăng nhập phải cách nhau từng này.
EVERY = timedelta(seconds=60)
# Yên từng này mới lấy bản sau khi sửa, sửa liên tục thì cũng không chờ quá mức dưới.
QUIET = timedelta(seconds=60)
LONGEST = timedelta(minutes=10)
AGAIN = timedelta(minutes=5)
CLEAN = timedelta(hours=12)


def watched():
    """{thiết bị: loại} EveSystem đọc hiểu nhật ký, đang dùng."""
    platforms = {
        row.device_id: row.platform
        for row in DeviceAccount.objects.exclude(platform="").order_by("purpose")
    }
    found = {}
    for device in Device.objects.filter(is_active=True):
        platform = platforms.get(device.pk) or guess_platform(device)
        if parse.can_read(platform):
            found[device] = platform
    return found


def addresses(devices):
    """{địa chỉ: thiết bị}. IP quản trị được ưu tiên hơn IP khác."""
    known = {device.pk: device for device in devices}
    rows = IpAddress.objects.filter(device__in=known).values_list("address", "device")
    found = {address: known[pk] for address, pk in rows}
    return found | {device.mgmt_ip: device for device in devices if device.mgmt_ip}


class Own:
    """Nhận ra việc do chính EveSystem làm. Không xét theo IP vì có thể đi qua NAT."""

    def __init__(self, since):
        self.automatic, self.admins = defaultdict(set), defaultdict(set)
        for row in DeviceAccount.objects.all():
            kind = self.automatic if row.is_automatic else self.admins
            kind[row.device_id].add(row.username.lower())
        late = Q(ended_at=None) | Q(ended_at__gte=since - write.SLACK)
        self.spans = defaultdict(list)
        opened = Session.objects.filter(late, asked_at__gte=since - timedelta(days=2))
        for row in opened:
            # Phiên đã hỏi mà không mở được thì chỉ tính trong vài phút.
            end = row.ended_at or (None if row.started_at else row.asked_at + LONGEST)
            # Trang quản trị do người dùng tự đăng nhập, thường bằng tài khoản quản trị đã khai báo.
            names = {row.username.lower()} if row.username else self.admins[row.device_id]
            self.spans[row.device_id].append((names, row.asked_at, end))
        changes = (
            *Target.objects.filter(late, started_at__isnull=False),
            *Rollback.objects.filter(late, started_at__isnull=False),
        )
        for row in changes:
            names = self.admins[row.device_id]
            self.spans[row.device_id].append((names, row.started_at, row.ended_at))

    def __call__(self, device, name, at):
        name = name.lower()
        if name in self.automatic[device.pk]:
            return True
        return any(
            name in names and start - write.SLACK <= at and (end is None or at <= end + write.SLACK)
            for names, start, end in self.spans[device.pk]
        )

    def is_busy(self, device, now):
        """Đang có phiên mở hoặc kịch bản chạy, xong việc sẽ tự lấy bản sau."""
        return any(end is None or now <= end + write.SLACK for _, _, end in self.spans[device.pk])


def _mark_of(line):
    return hashlib.sha256(f"{line.stamp}\n{line.text}".encode()).hexdigest()


def collect(now):
    """Đọc các dòng mới. Trả về số dòng vừa nhận ra."""
    mark = Mark.objects.first() or Mark.objects.create(seen_to=now)
    platforms = watched()
    places = addresses(platforms)
    if not places:
        return 0
    start = max(mark.seen_to - OVERLAP, now - CATCH_UP)
    look = store.Look(
        start=store.stamp(start),
        end=store.stamp(now + timedelta(seconds=1)),
        addresses=tuple(places),
    )
    lines = store.follow(look, parse.WANTED, MOST)
    own, rows = Own(start), []
    for line in lines:
        device = places.get(line.address)
        if device is None or not (found := parse.read(platforms[device], line.whole)):
            continue
        rows.append(
            Seen(
                device=device,
                at=line.at,
                mark=_mark_of(line),
                kind=found.kind,
                username=found.user,
                address=found.address,
                via=found.via,
                text=found.text,
                is_own=own(device, found.user, line.at),
            )
        )
    known = set(
        Seen.objects.filter(mark__in=[row.mark for row in rows]).values_list("device_id", "mark")
    )
    new = [row for row in rows if (row.device_id, row.mark) not in known]
    Seen.objects.bulk_create(new, ignore_conflicts=True)
    alarm.answer_logins([row for row in new if now - row.at < alarm.LOGIN_LASTS], now)
    # Nhiều quá một lượt thì lượt sau đọc tiếp từ dòng cuối. Cả lượt cùng một mốc giờ thì bước qua.
    is_full = len(lines) >= MOST
    mark.seen_to = max(lines[-1].at + OVERLAP, mark.seen_to) if is_full else now
    if is_full and not new:
        mark.seen_to += OVERLAP
    mark.save()
    return len(new)


def _runs_since(device, moment):
    runs = device.config_runs.filter(what=ConfigRun.What.CONFIG, asked_at__gte=moment)
    return list(runs.order_by("id"))


def answer_logins(now, readers):
    """Có người đăng nhập thẳng thì lấy ngay bản trước khi họ sửa."""
    waiting = Seen.objects.filter(kind=Kind.LOGIN, is_own=False, run=None, entry=None)
    groups = defaultdict(list)
    for row in waiting.filter(at__gte=now - CATCH_UP, device__in=readers).select_related("device"):
        groups[row.device].append(row)
    for device, rows in groups.items():
        recent = _runs_since(device, now - EVERY)
        after = [run for run in recent if run.asked_at >= rows[-1].at or run.done_at is None]
        if not after and recent and any(run.why == Why.LOGIN for run in recent):
            continue
        run = after[-1] if after else ask(device, Why.LOGIN)
        Seen.objects.filter(pk__in=[row.pk for row in rows]).update(run=run)


def answer_edits(now, readers, own):
    """Sửa xong, yên một lúc thì lấy bản sau khi sửa."""
    waiting = Seen.objects.filter(
        Q(kind=Kind.EDIT, entry=None) | Q(kind=Kind.LOGOUT, is_own=False, run=None),
        at__gte=now - CATCH_UP,
    )
    groups = defaultdict(list)
    for row in waiting.select_related("device"):
        groups[row.device].append(row)
    for device, rows in groups.items():
        edits = [row for row in rows if row.kind == Kind.EDIT]
        newest, oldest = rows[-1].at, rows[0].at
        if now - newest < QUIET and now - oldest < LONGEST:
            continue
        if all(row.is_own for row in rows) and own.is_busy(device, now):
            continue
        if device.pk not in readers:
            if edits:
                write.add(device, device.configs.first(), None, edits=edits, now=now)
            _handled(rows)
            continue
        runs = _runs_since(device, newest)
        if any(run.done_at is None for run in runs):
            continue
        if any(run.is_good for run in runs) and not edits:
            _handled(rows)
        elif len(runs) >= 3 and edits and not any(run.is_good for run in runs):
            # Ba lần đều không đọc được: vẫn phải có trong nhật ký, đêm nay đọc được thì bổ sung.
            write.add(device, device.configs.first(), None, edits=edits, now=now)
        elif not runs or now - runs[-1].done_at >= AGAIN:
            run = ask(device, Why.EDIT)
            _handled([row for row in rows if row.kind == Kind.LOGOUT], run)


def _handled(rows, run=None):
    """Đăng xuất chỉ cần một lần đọc. run trống thì ghi lần đọc gần nhất cho biết đã xét."""
    for row in rows:
        run = run or row.device.config_runs.order_by("-id").first()
        if row.kind == Kind.LOGOUT:
            if run is None:
                row.delete()
            else:
                Seen.objects.filter(pk=row.pk).update(run=run)


def listen(now, readers, places):
    """Lần đọc nào của EveSystem cũng phải để lại một tin đăng nhập trong nhật ký."""
    ears = {ear.device_id: ear for ear in Ear.objects.all()}
    own_addresses = defaultdict(list)
    for address, device in places.items():
        own_addresses[device.pk].append(address)
    runs = ConfigRun.objects.filter(
        device__in=set(readers) & set(own_addresses),
        done_at__lte=now - QUIET,
        asked_at__gte=max(Mark.objects.get().began_at, now - CATCH_UP),
        result__in=(ConfigRun.Result.NEW, ConfigRun.Result.SAME),
    )
    for run in runs.order_by("device_id", "-id").distinct("device_id").select_related("device"):
        ear = ears.get(run.device_id)
        if ear and ear.run >= run.pk:
            continue
        start, end = run.asked_at - write.SLACK, run.done_at + QUIET
        logins = run.device.seen.filter(kind=Kind.LOGIN, is_own=True)
        if logins.filter(at__gte=start, at__lte=end).exists():
            state = State.GOOD
        else:
            look = store.Look(
                start=store.stamp(now - timedelta(hours=1)),
                end=store.stamp(now),
                addresses=tuple(own_addresses[run.device_id]),
            )
            state = State.DEAF if store.count(look) else State.SILENT
        ear = ear or Ear(device=run.device)
        ear.run, ear.state, ear.checked_at = run.pk, state, now
        if ear.is_good:
            ear.told_at = None
        ear.save()


def tell_silent(now):
    """Báo một lần cho mỗi thiết bị, gộp chung một tin sau khi đã đọc hết loạt ban đêm."""
    bad = Ear.objects.exclude(state=State.GOOD).filter(told_at=None, device__is_active=True)
    nights = ConfigRun.objects.filter(why=Why.NIGHT, asked_at__gte=now - timedelta(hours=2))
    if not nights.exists() or nights.waiting().exists():
        return
    bad = [ear for ear in bad.select_related("device") if nights.filter(pk=ear.run).exists()]
    if bad:
        devices_silent.send(sender=Ear, devices=[ear.device for ear in bad])
        Ear.objects.filter(pk__in=[ear.pk for ear in bad]).update(told_at=now)


class Watcher:
    """Vòng lặp của container theo-doi."""

    def __init__(self):
        self.is_down = False
        self.cleaned_at = None
        # Lần tới được phép đếm lại. Đếm cả kho nên không làm ở mọi lượt.
        self.next = {}

    def _is_time(self, name, now, every):
        if now < self.next.get(name, now):
            return False
        self.next[name] = now + every
        return True

    def tick(self):
        now = timezone.now()
        readers = set(accounts().values_list("device_id", flat=True))
        try:
            collect(now)
            places = addresses(watched())
            listen(now, readers, places)
            if places and self._is_time("guesses", now, alarm.GUESS_EVERY):
                alarm.watch_guesses(places, now)
            if self._is_time("volume", now, alarm.VOLUME_EVERY):
                alarm.watch_volume(now)
            self.is_down = False
        except (store.StoreDown, store.TooWide) as problem:
            if not self.is_down:
                log.warning("Chưa hỏi được kho nhật ký (%s), sẽ đọc bù", type(problem).__name__)
            self.is_down = True
        answer_logins(now, readers)
        answer_edits(now, readers, Own(now - CATCH_UP))
        tell_silent(now)
        if self.cleaned_at is None or now - self.cleaned_at > CLEAN:
            Seen.objects.filter(at__lt=now - Seen.KEEP, entry=None).delete()
            self.cleaned_at = now
