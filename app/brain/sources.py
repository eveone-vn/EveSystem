"""Đổi dữ liệu của EveSystem thành chữ để tra cứu.

Mỗi loại nội dung là một Source. Phiên bản sau thêm sơ đồ, cấu hình thì thêm một
Source vào SOURCES, phần tìm kiếm không phải sửa.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time

from django.db.models import Prefetch
from django.utils import timezone

from alerts.models import Incident
from backups.models import BackupJob
from expiry.models import Expiry
from inventory.models import Device, Site
from masking.secrets import redact
from plans.models import Plan, Procedure, ProcedureVersion
from playbooks.models import Playbook, PlaybookVersion
from playbooks.rules import Platform
from security.models import Finding
from work.models import Task, TaskNote

from .models import Document, Kind, Page


@dataclass
class Draft:
    """Một mục chỉ mục chưa lưu."""

    title: str
    body: str
    at: datetime | None = None
    label: str = ""
    device_id: int | None = None
    site_id: int | None = None


def _day(day):
    return timezone.make_aware(datetime.combine(day, time(12)))


def _date(day):
    return f"{day:%d/%m/%Y}" if day else ""


def _time(at):
    return f"{timezone.localtime(at):%H:%M %d/%m/%Y}" if at else ""


def lines(facts):
    return "\n".join(f"{name}: {value}" for name, value in facts if value)


def site_facts(site):
    return [("Địa chỉ", site.address), ("Ghi chú", redact(site.note))]


def device_facts(device):
    return [
        ("Loại", device.get_kind_display()),
        ("Địa điểm", ", ".join(filter(None, [device.site.name, device.place]))),
        ("Hãng, model", " ".join(filter(None, [device.vendor, device.model]))),
        ("Serial", device.serial),
        ("Firmware", device.firmware),
        ("IP quản trị", device.mgmt_ip),
        ("Trang quản trị", device.mgmt_url),
        ("Bảo hành tới", _date(device.warranty_until)),
        ("Tình trạng", "" if device.is_active else "Đã ngừng dùng"),
        ("Ghi chú", redact(device.note)),
    ]


def _site(site):
    yield Draft(site.name, lines(site_facts(site)), site_id=site.pk)


def _device(device):
    yield Draft(
        device.name,
        lines(device_facts(device)),
        device_id=device.pk,
        site_id=device.site_id,
    )


def _task(task):
    if task.cancel_reason:
        return
    where = task.device.name if task.device else ""
    facts = [
        ("Loại việc", task.get_kind_display()),
        ("Ngày", _date(task.show_day)),
        ("Thiết bị", where),
        ("Địa điểm", task.site.name if task.site else ""),
        ("Kết quả", task.result),
        *(("Ghi bổ sung", note.text) for note in task.notes.all()),
    ]
    body = redact(lines(facts))
    yield Draft(
        redact(task.title),
        body,
        _day(task.show_day),
        device_id=task.device_id,
        site_id=task.site_id,
    )


def _plan(plan):
    facts = [
        ("Loại việc", plan.get_kind_display()),
        ("Chu kỳ", plan.repeats),
        ("Lần tới", _date(plan.next_on) if plan.is_active else "Đã tạm dừng"),
        ("Thiết bị", plan.device),
        ("Địa điểm", plan.site),
        ("Quy trình", plan.procedure),
    ]
    yield Draft(
        redact(plan.name),
        lines(facts),
        _day(plan.next_on),
        device_id=plan.device_id,
        site_id=plan.site_id,
    )


def _procedure(procedure):
    versions = list(procedure.versions.all()[:1])
    if not versions:
        return
    steps = "\n".join(f"{i}. {step['text']}" for i, step in enumerate(versions[0].steps, 1))
    state = "" if procedure.is_active else "\nĐã ngừng dùng"
    yield Draft(redact(procedure.name), redact(steps) + state, versions[0].created_at)


def _playbook(playbook):
    versions = list(playbook.versions.all()[:1])
    if not versions:
        return
    version = versions[0]
    steps = "\n".join(
        f"{i}. {step['title']} ({Platform(step['platform']).label})\n{step['command']}"
        for i, step in enumerate(version.content["steps"], 1)
    )
    state = "Đã duyệt" if version.approved_at else "Chờ duyệt"
    facts = [
        ("Dùng khi nào", playbook.summary),
        ("Mức", version.get_level_display()),
        ("Trạng thái", state if playbook.is_active else "Đã ngừng dùng"),
    ]
    yield Draft(redact(playbook.name), redact(lines(facts) + "\n" + steps), version.created_at)


def _finding(finding):
    facts = [
        ("Mức", finding.get_level_display()),
        ("Trạng thái", finding.get_state_display()),
        ("Lý do", finding.reason),
        ("Ở đâu", finding.where),
        ("Hạn xử lý", _date(finding.due_on)),
        ("Vì sao nguy hiểm", finding.why),
        # Che từng phần trước khi ghép, nhãn đứng trước làm lệch cách nhận ra dòng cấu hình.
        ("Bằng chứng", redact(finding.evidence)),
        ("Cách sửa", redact(finding.fix)),
    ]
    site = finding.device.site_id if finding.device else None
    yield Draft(
        redact(finding.title), redact(lines(facts)), finding.first_seen,
        device_id=finding.device_id, site_id=site,
    )  # fmt: skip


def _expiry(item):
    facts = [
        ("Loại", item.get_kind_display()),
        ("Hết hạn", _date(item.expires_on)),
        ("Thiết bị", item.device),
        ("Địa điểm", item.site),
        ("Tình trạng", "" if item.is_active else "Đã ngừng theo dõi"),
        ("Ghi chú", redact(item.note)),
    ]
    yield Draft(
        redact(item.name),
        lines(facts),
        _day(item.expires_on),
        device_id=item.device_id,
        site_id=item.site_id,
    )


def _incident(incident):
    # Không ghi "đã kéo dài", số này đổi từng phút nên nội dung lưu lại sẽ sai ngay.
    facts = [
        ("Loại sự cố", incident.get_kind_display()),
        ("Mức", incident.get_level_display()),
        ("Tình trạng", "Đang mở" if incident.is_open else "Đã hết"),
        ("Bắt đầu", _time(incident.started_at)),
        ("Hết lúc", _time(incident.ended_at)),
        ("Thiết bị", incident.device),
        ("Địa điểm", incident.site),
        ("Việc xử lý", incident.task and redact(incident.task.title)),
    ]
    yield Draft(
        redact(incident.title),
        lines(facts),
        incident.started_at,
        device_id=incident.device_id,
        site_id=incident.site_id,
    )


def _backup(job):
    facts = [
        ("NAS", job.source.device.name),
        ("Kết quả gần nhất", job.get_last_state_display()),
        ("Nhận lúc", _time(job.last_at)),
        ("Lần đạt gần nhất", _time(job.last_ok_at)),
        ("Tình trạng", "" if job.is_watched else "Không theo dõi"),
    ]
    yield Draft(
        redact(job.name),
        lines(facts),
        job.last_at,
        device_id=job.source.device_id,
        site_id=job.source.device.site_id,
    )


def _page(page):
    if page.deleted_at is None:
        yield Draft(
            page.title,
            redact(page.body),
            page.updated_at,
            device_id=page.device_id,
            site_id=page.site_id,
        )


def _document(document):
    if document.deleted_at is not None:
        return
    parts = document.parts or [{"label": "", "text": ""}]
    for i, part in enumerate(parts):
        note = f"{document.note}\n" if document.note and not i else ""
        yield Draft(
            document.name, redact(note + part["text"]), document.added_at, label=part["label"]
        )


@dataclass(frozen=True)
class Source:
    kind: Kind
    model: type
    rows: Callable
    build: Callable
    url: str
    # Bảng con, tên cột trỏ về dòng gốc: đổi bảng con thì dựng lại dòng gốc.
    children: tuple = field(default=())


SOURCES = [
    Source(Kind.SITE, Site, lambda: Site.objects.all(), _site, "sb-dia-diem"),
    Source(
        Kind.DEVICE,
        Device,
        lambda: Device.objects.select_related("site"),
        _device,
        "sb-thiet-bi",
    ),
    Source(
        Kind.TASK,
        Task,
        lambda: Task.objects.select_related("device", "site").prefetch_related("notes"),
        _task,
        "viec",
        ((TaskNote, "task_id"),),
    ),
    Source(
        Kind.PLAN,
        Plan,
        lambda: Plan.objects.select_related("device", "site", "procedure"),
        _plan,
        "ke-hoach-sua",
    ),
    Source(
        Kind.PROCEDURE,
        Procedure,
        lambda: Procedure.objects.prefetch_related(
            Prefetch("versions", ProcedureVersion.objects.order_by("-number"))
        ),
        _procedure,
        "quy-trinh-xem",
        ((ProcedureVersion, "procedure_id"),),
    ),
    Source(
        Kind.PLAYBOOK,
        Playbook,
        lambda: Playbook.objects.prefetch_related(
            Prefetch("versions", PlaybookVersion.objects.order_by("-number"))
        ),
        _playbook,
        "kich-ban",
        ((PlaybookVersion, "playbook_id"),),
    ),
    Source(
        Kind.EXPIRY,
        Expiry,
        lambda: Expiry.objects.select_related("device", "site"),
        _expiry,
        "het-han-sua",
    ),
    Source(
        Kind.INCIDENT,
        Incident,
        lambda: Incident.objects.select_related("device", "site", "task"),
        _incident,
        "su-co-xem",
    ),
    Source(
        Kind.FINDING,
        Finding,
        lambda: Finding.objects.select_related("device"),
        _finding,
        "phat-hien",
    ),
    Source(
        Kind.BACKUP,
        BackupJob,
        lambda: BackupJob.objects.select_related("source__device"),
        _backup,
        "backup-job",
    ),
    Source(Kind.PAGE, Page, lambda: Page.objects.alive(), _page, "sb-trang"),
    Source(Kind.DOCUMENT, Document, lambda: Document.objects.alive(), _document, "sb-tai-lieu"),
]
BY_KIND = {source.kind: source for source in SOURCES}
# Nhóm hiện ở cột "Loại trang".
GROUPS = [
    ("thiet-bi", "Thiết bị, địa điểm", (Kind.DEVICE, Kind.SITE)),
    ("quy-trinh", "Quy trình, kế hoạch, kịch bản", (Kind.PROCEDURE, Kind.PLAN, Kind.PLAYBOOK)),
    ("viec", "Việc đã ghi", (Kind.TASK,)),
    ("het-han", "Ngày hết hạn", (Kind.EXPIRY,)),
    ("su-co", "Sự cố, backup, bảo mật", (Kind.INCIDENT, Kind.BACKUP, Kind.FINDING)),
    ("trang", "Trang của anh", (Kind.PAGE,)),
    ("tai-lieu", "Tài liệu tải lên", (Kind.DOCUMENT,)),
]
