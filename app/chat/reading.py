"""Phần trợ lý đọc được: trang Second Brain, số liệu, danh sách.

Trang có chữ tự do nên phải được người dùng xem bản đã che một lần. Số liệu, danh sách
chỉ gồm trường có sẵn khuôn (loại, mức, ngày, tên thiết bị) nên che xong là gửi.
"""

import hashlib
import re
from datetime import timedelta

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from alerts.models import Incident
from alerts.models import Level as IncidentLevel
from assistant import gather
from backups.models import BackupJob
from brain import index, words
from brain.models import Kind, closed_to_ai
from brain.sources import BY_KIND
from expiry.models import Expiry
from inventory.models import Device
from masking.mask import Masker
from playbooks import content as contents
from work.models import Task

from .models import Seen

ENTRY_KEY = re.compile(r"([a-z]{1,20}):([0-9a-f-]{1,36})(?::(\d{1,6}))?")

# Do người ngoài, thiết bị viết ra nên có thể chứa câu cài bẫy.
OUTSIDE = {Kind.DOCUMENT, Kind.FINDING, Kind.BACKUP, Kind.INCIDENT, Kind.CONFIG}
MOST_FOUND = 4
MOST_ROWS = 40
SOON = 60


def key_of(entry):
    return f"{entry.kind}:{entry.object_id}:{entry.part}"


def link_of(entry):
    return {
        "kind": entry.kind,
        "id": entry.object_id,
        "part": entry.part,
        "title": entry.title + (f", {entry.label}" if entry.label else ""),
    }


def short_key(entry):
    """Mã AI dùng để chỉ một trang. Phần đầu tiên thì không cần ghi số phần."""
    return f"{entry.kind}:{entry.object_id}" + (f":{entry.part}" if entry.part else "")


def is_closed(entry):
    return closed_to_ai(entry.kind).filter(object_id=entry.object_id).exists()


def _seen(entry):
    where = {"kind": entry.kind, "object_id": entry.object_id, "part": entry.part}
    return Seen.objects.filter(**where).first() or Seen(**where)


def whole(entry, hide):
    """Chữ của trang sau khi bỏ những đoạn người dùng chọn che thêm."""
    title = f"{entry.title}, {entry.label}" if entry.label else entry.title
    text = f"Trang: {title} ({Kind(entry.kind).label})\n{entry.body}"
    for more in hide:
        text = re.sub(re.escape(more), gather.HIDDEN, text, flags=re.IGNORECASE)
    return gather.unfence(text)


def preview(entry):
    """Bản đã che để người dùng xem. Luôn đánh số nhãn từ đầu để hai lần xem so được với nhau."""
    masker = Masker(known=gather.known_names())
    seen = _seen(entry)
    masked = masker.mask(whole(entry, seen.hide))
    digest = hashlib.sha256(masked.text.encode()).hexdigest()
    return seen, masked, digest


def is_seen(entry):
    seen, masked, digest = preview(entry)
    return not masked.blocked and seen.digest == digest


class Desk:
    """Nơi trợ lý lấy dữ liệu. Bộ chấm thay lớp này bằng dữ liệu bịa."""

    def __init__(self, user=None):
        self.user = user

    def entries(self):
        return index.open_to(self.user)

    def find(self, text):
        """Trang khớp câu tìm nhất, gồm cả trang không được gửi AI."""
        terms = self.terms(text)
        found = index.closest(terms, for_ai=False, among=self.entries())[:12]
        # Trang chỉ trùng một từ chung chung thì không cần.
        close = [e for e in found if e.rank >= found[0].rank * gather.CLOSE_ENOUGH]
        bodies = index.bodies(close)
        for entry in close:
            entry.body = bodies[entry.pk]
        return close[:MOST_FOUND]

    @staticmethod
    def terms(text):
        split = words.split(text, 30)
        return [word for word in split if word not in gather.NOISE and len(word) > 1][:12]

    def open(self, kind, pk, part):
        return self.entries().filter(kind=kind, object_id=str(pk), part=part).first()

    def parts(self, entry):
        return self.entries().filter(kind=entry.kind, object_id=entry.object_id).count()

    def is_closed(self, entry):
        return is_closed(entry)

    def is_seen(self, entry):
        return is_seen(entry)

    def whole(self, entry):
        return whole(entry, _seen(entry).hide)

    def status(self, device):
        return _status(device)

    def rows(self, kind):
        return LISTS[kind][1]()

    def device(self, name):
        """Thiết bị theo tên. Trùng tên thì không đoán."""
        found = list(Device.objects.filter(name__iexact=name, is_active=True)[:2])
        return found[0] if len(found) == 1 else None


def _date(day):
    return f"{day:%d/%m/%Y}" if day else "chưa có"


def _time(at):
    return f"{timezone.localtime(at):%H:%M %d/%m/%Y}" if at else "chưa có"


def _incident(row):
    where = row.device or row.site or "nhiều nơi"
    since = f"từ {_time(row.started_at)}"
    facts = [f"incident:{row.pk}", row.get_kind_display(), row.get_level_display()]
    return ", ".join([*facts, str(where), since])


def _task(row):
    states = {"qua-han": "quá hạn", "dang-lam": "đang làm", "da-chot": "đã chốt"}
    state = states.get(row.state, "chưa làm")
    where = row.device or row.site or "không gắn thiết bị"
    return f"task:{row.pk}, {row.get_kind_display()}, {state}, hạn {_date(row.due_on)}, {where}"


def _expiry(row):
    where = row.device or row.site or "không gắn thiết bị"
    return f"expiry:{row.pk}, {row.get_kind_display()}, hết hạn {_date(row.expires_on)}, {where}"


def _device(row):
    facts = [f"device:{row.pk}", row.name, row.get_kind_display(), row.site.name]
    facts += [row.vendor, row.model, row.firmware and f"firmware {row.firmware}", row.mgmt_ip]
    return ", ".join(str(fact) for fact in facts if fact)


def _backup(row):
    last = f"{row.get_last_state_display()} lúc {_time(row.last_at)}"
    return f"backup:{row.pk}, {row.source.device}, {last}, đạt gần nhất {_time(row.last_ok_at)}"


def _playbook(pk, version):
    fields = ", ".join(f"{f['key']} ({f['type']})" for f in version.content["inputs"]) or "không"
    used_for = ", ".join(p.label for p in contents.platforms(version.content))
    return f"playbook:{pk}, {version.get_level_display()}, {used_for}, ô cần nhập: {fields}"


def _open_tasks():
    rows = Task.objects.kept().filter(closed_at=None).select_related("device", "site")
    return [_task(row) for row in rows.order_by("due_on", "pk")]


def _recent_tasks():
    rows = Task.objects.kept().with_day().select_related("device", "site")
    since = timezone.localdate() - timedelta(days=7)
    rows = rows.filter(day__gte=since, closed_at__isnull=False)
    return [_task(row) for row in rows.order_by("-day", "-pk")]


def _open_incidents():
    return [_incident(row) for row in Incident.objects.open().select_related("device", "site")]


def _soon():
    until = timezone.localdate() + timedelta(days=SOON)
    rows = Expiry.objects.filter(is_active=True, expires_on__lte=until)
    return [_expiry(row) for row in rows.select_related("device", "site")]


def _closed_ids(kind):
    return set(closed_to_ai(kind).values_list("object_id", flat=True))


def _devices():
    closed = _closed_ids(Kind.DEVICE)
    rows = Device.objects.filter(is_active=True).select_related("site")
    return [_device(row) for row in rows if str(row.pk) not in closed]


def _backups():
    return [_backup(row) for row in BackupJob.objects.watched().select_related("source__device")]


def _playbooks():
    closed = _closed_ids(Kind.PLAYBOOK)
    found = gather.usable_playbooks().items()
    return [_playbook(pk, version) for pk, version in found if str(pk) not in closed]


LISTS = {
    "thiet_bi": ("Thiết bị đang dùng", _devices),
    "viec_chua_xong": ("Việc chưa xong, hạn gần nhất trước", _open_tasks),
    "viec_7_ngay": ("Việc đã chốt trong 7 ngày qua", _recent_tasks),
    "su_co_dang_mo": ("Sự cố đang mở", _open_incidents),
    "sap_het_han": (f"Mục hết hạn trong {SOON} ngày tới, gồm mục đã quá hạn", _soon),
    "backup": ("Job backup đang theo dõi", _backups),
    "kich_ban": ("Kịch bản lệnh đã duyệt", _playbooks),
}


def _status(device):
    today = timezone.localdate()
    incidents = Incident.objects.open()
    tasks = Task.objects.kept().filter(closed_at=None)
    expiries = Expiry.objects.filter(is_active=True)
    lines = [f"Lúc {_time(timezone.now())}"]
    if device:
        incidents = incidents.filter(device=device)
        tasks, expiries = tasks.filter(device=device), expiries.filter(device=device)
        lines += [_device(device), f"Bảo hành tới: {_date(device.warranty_until)}"]
        if not device.is_active:
            lines.append("Thiết bị đã ngừng dùng")
    by_level = dict(incidents.values_list("level").annotate(n=Count("id")).order_by())
    counts = ", ".join(f"{level.label}: {by_level.get(level, 0)}" for level in IncidentLevel)
    lines.append(f"Sự cố đang mở: {sum(by_level.values())} ({counts})")
    lines += [f"- {_incident(row)}" for row in incidents.select_related("device", "site")[:10]]
    late = tasks.filter(due_on__lt=today).count()
    lines.append(f"Việc chưa xong: {tasks.count()}, trong đó quá hạn: {late}")
    soon = expiries.filter(expires_on__lte=today + timedelta(days=30)).count()
    lines.append(f"Mục hết hạn trong 30 ngày tới: {soon}")
    if not device:
        jobs = BackupJob.objects.watched()
        bad = jobs.exclude(last_state=BackupJob.State.OK).count()
        lines.append(f"Job backup đang theo dõi: {jobs.count()}, lần gần nhất chưa đạt: {bad}")
        lines.append(f"Thiết bị đang dùng: {Device.objects.filter(is_active=True).count()}")
    return lines


# Mã trang trong câu trả lời

CITED = re.compile(
    rf"(?<![\w:/-])\[?({'|'.join(Kind.values)}):([0-9a-f-]{{1,36}})(?::\d+)?\]?(?![\w-])"
)
# Trong ghi chú chỉ nối được tới các loại này bằng [[tên]].
LINKED = {Kind.PAGE, Kind.DEVICE, Kind.SITE}


def cited(text, user):
    """Tách câu trả lời thành từng đoạn: chữ thường, hoặc trang AI nhắc tới.

    Địa chỉ do EveSystem dựng từ mã có thật. Mã AI đặt ra thì để nguyên chữ.
    """
    keys = {(m[1], m[2]) for m in CITED.finditer(text)}
    found = {}
    for kind in {kind for kind, _ in keys}:
        rows = index.open_to(user).filter(
            kind=kind, object_id__in=[pk for k, pk in keys if k == kind], part=0
        )
        found |= {(row.kind, row.object_id): row for row in rows.only("kind", "object_id", "title")}
    at = 0
    for match in CITED.finditer(text):
        entry = found.get((match[1], match[2]))
        if entry is None:
            continue
        yield text[at : match.start()], None
        yield entry.title, entry
        at = match.end()
    yield text[at:], None


def with_urls(pages):
    """Trang đã đọc kèm địa chỉ do EveSystem dựng."""
    return [page | {"url": reverse(BY_KIND[page["kind"]].url, args=[page["id"]])} for page in pages]


def as_note(text, user):
    """Câu trả lời viết lại cho ghi chú: mã trang thành [[tên]]."""
    return "".join(
        f"[[{piece}]]" if entry and entry.kind in LINKED else piece
        for piece, entry in cited(text, user)
    )
