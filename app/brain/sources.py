"""Đổi dữ liệu của EveSystem thành chữ để tra cứu.

Mỗi loại nội dung là một Source. Thêm loại mới thì thêm một Source vào SOURCES, phần
tìm kiếm không phải sửa.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time
from operator import attrgetter

from django.db.models import Prefetch, Q
from django.utils import timezone

from alerts.models import Incident
from backups.models import BackupJob
from configs.models import ConfigText
from diagram.models import (
    BackupCopy,
    InternetLine,
    Link,
    OpenPolicy,
    ServerRole,
    Zone,
    ZoneRule,
)
from expiry.models import Expiry
from inventory.models import Device, Site
from ipam.models import IpAddress, Subnet, Vlan
from masking.secrets import redact
from plans.models import Plan, Procedure, ProcedureVersion
from playbooks.models import Playbook, PlaybookVersion
from playbooks.rules import Platform
from security.models import Finding
from work.models import Task, TaskNote

from .extract import chunks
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
    owner_id: int | None = None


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


def _split(title, rows, **more):
    """Trang dài thì chia phần, trợ lý đọc từng phần, tìm kiếm chỉ đúng phần có chữ cần tìm."""
    parts = list(chunks(rows, lambda number: f"Phần {number}"))
    for label, text in parts:
        yield Draft(title, text, label=label if len(parts) > 1 else "", **more)


def _end(device, port, home):
    where = f" ở {device.site.name}" if device.site_id != home else ""
    return f"{device.name}{where} cổng {port}" if port else f"{device.name}{where}"


def _section(name, rows):
    return [f"{name}:", *(f"- {row}" for row in rows)] if rows else []


def _joined(*parts):
    return ", ".join(str(part) for part in parts if part)


def _diagram(site):
    """Mọi thứ đã khai trên sơ đồ của một địa điểm, viết thành chữ."""
    links = Link.objects.shown().filter(Q(a__site=site) | Q(b__site=site))
    internet = InternetLine.objects.filter(device__site=site, device__is_active=True)
    roles = ServerRole.objects.filter(device__site=site, device__is_active=True)
    copies = BackupCopy.objects.filter(nas__site=site, nas__is_active=True)
    rules = ZoneRule.objects.filter(source__site=site)
    policies = OpenPolicy.objects.filter(source__site=site)
    blocks = [
        *_section(
            "Đường Internet",
            [
                _joined(
                    f"{row.name} vào {_end(row.device, row.port, site.pk)}", row.speed, row.note
                )
                for row in internet.select_related("device")
            ],
        ),
        *_section(
            "Đường nối",
            [
                _joined(
                    f"{_end(row.a, row.a_port, site.pk)} nối {_end(row.b, row.b_port, site.pk)}",
                    row.get_kind_display(),
                    "cần xác nhận lại" if row.needs_check else "",
                    row.note,
                )
                for row in links.select_related("a__site", "b__site")
            ],
        ),
        *_section(
            "Máy chủ, máy ảo",
            [
                _joined(
                    row.device.name,
                    row.role,
                    row.host and f"chạy trên {row.host}",
                    row.backup_to and f"backup về {row.backup_to}",
                )
                for row in roles.select_related("device", "host", "backup_to").order_by(
                    "device__name"
                )
            ],
        ),
        *_section(
            "Bản sao backup",
            [
                _joined(
                    f"{row.name} chép từ {row.nas}",
                    "nằm ngoài địa điểm này" if row.is_offsite else "",
                    row.note,
                )
                for row in copies.select_related("nas")
            ],
        ),
        *_section(
            "VLAN",
            [
                _joined(vlan, *(f"dải {subnet}" for subnet in vlan.subnets.all()))
                for vlan in site.vlans.prefetch_related("subnets")
            ],
        ),
        *_section(
            "Vùng an ninh",
            [_joined(row.name, row.get_trust_display(), row.text) for row in site.zones.all()],
        ),
        *_section(
            "Quy định giữa các vùng",
            [
                _joined(f"{row}: {'cho phép' if row.is_allowed else 'chặn'}", row.services)
                for row in rules.select_related("source", "target")
            ],
        ),
        *_section(
            "Policy đang mở",
            [
                _joined(f"{row.name}: {row.source} tới {row.target}", row.services, row.reason)
                for row in policies.select_related("source", "target")
            ],
        ),
    ]
    if blocks:
        rows = redact("\n".join(blocks)).splitlines()
        yield from _split(f"Sơ đồ mạng {site.name}", rows, site_id=site.pk)


def _subnet(subnet):
    dhcp = f"{subnet.dhcp_from} tới {subnet.dhcp_to}" if subnet.dhcp_from else ""
    facts = [
        ("Địa điểm", subnet.site.name),
        ("Dải IP", subnet.network),
        ("Dùng cho", subnet.name),
        ("VLAN", subnet.vlan),
        ("Gateway", subnet.gateway),
        ("DHCP cấp", dhcp),
        ("Ghi chú", subnet.note),
    ]
    used = [
        _joined(
            f"{row.address}: {row.owner or 'chưa ghi tên'}",
            "giữ chỗ" if row.state == IpAddress.State.RESERVED else "",
            row.note,
        )
        for row in subnet.addresses.all()
    ]
    text = "\n".join([lines(facts), *_section("Địa chỉ đã gán", used)])
    title = _joined(f"Dải IP {subnet.network}", subnet.name or subnet.vlan)
    yield from _split(title, redact(text).splitlines(), site_id=subnet.site_id)


def _config(kept):
    head = [f"Thiết bị: {kept.device.name}", f"Cấu hình lấy lúc: {_time(kept.copy.taken_at)}"]
    if kept.is_cut:
        head.append("Cấu hình quá dài, chỉ tìm được trong phần đầu.")
    yield from _split(
        f"Cấu hình {kept.device.name}",
        [*head, *kept.text.splitlines()],
        at=kept.copy.taken_at,
        device_id=kept.device_id,
        site_id=kept.device.site_id,
    )


def _page(page):
    if page.deleted_at is None:
        yield Draft(
            page.title,
            redact(page.body),
            page.updated_at,
            device_id=page.device_id,
            site_id=page.site_id,
            owner_id=page.owner_id,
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
    # Bảng con, hàm trả về mã các dòng gốc: đổi, xoá dòng con thì dựng lại các dòng gốc đó.
    children: tuple = field(default=())


def _by(*names):
    """Đọc mã dòng gốc theo tên cột, ví dụ "a.site_id"."""
    return lambda row: {found for name in names if (found := attrgetter(name)(row))}


def _sites_of(device):
    """Địa điểm có sơ đồ nhắc tới thiết bị này. Chưa khai gì thì không có trang nào phải dựng."""
    ends = Link.objects.of_device(device).values_list("a__site_id", "b__site_id")
    found = {pk for pair in ends for pk in pair}
    for rows in (
        InternetLine.objects.filter(device=device).values_list("device__site_id", flat=True),
        ServerRole.objects.filter(
            Q(device=device) | Q(host=device) | Q(backup_to=device)
        ).values_list("device__site_id", flat=True),
        BackupCopy.objects.filter(nas=device).values_list("nas__site_id", flat=True),
    ):
        found.update(rows)
    return found


def _subnets_of(device):
    return set(IpAddress.objects.filter(device=device).values_list("subnet_id", flat=True))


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
        ((TaskNote, _by("task_id")),),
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
        ((ProcedureVersion, _by("procedure_id")),),
    ),
    Source(
        Kind.PLAYBOOK,
        Playbook,
        lambda: Playbook.objects.prefetch_related(
            Prefetch("versions", PlaybookVersion.objects.order_by("-number"))
        ),
        _playbook,
        "kich-ban",
        ((PlaybookVersion, _by("playbook_id")),),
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
    Source(
        Kind.DIAGRAM,
        Site,
        lambda: Site.objects.all(),
        _diagram,
        "sb-so-do",
        (
            (Link, _by("a.site_id", "b.site_id")),
            (InternetLine, _by("device.site_id")),
            (ServerRole, _by("device.site_id")),
            (BackupCopy, _by("nas.site_id")),
            (Vlan, _by("site_id")),
            (Subnet, _by("site_id")),
            (Zone, _by("site_id")),
            (ZoneRule, _by("source.site_id")),
            (OpenPolicy, _by("source.site_id")),
            (Device, _sites_of),
        ),
    ),
    Source(
        Kind.SUBNET,
        Subnet,
        lambda: Subnet.objects.select_related("site", "vlan").prefetch_related(
            Prefetch("addresses", IpAddress.objects.select_related("device"))
        ),
        _subnet,
        "sb-dai-ip",
        ((IpAddress, _by("subnet_id")), (Device, _subnets_of)),
    ),
    Source(
        Kind.CONFIG,
        ConfigText,
        lambda: ConfigText.objects.select_related("device", "copy"),
        _config,
        "sb-cau-hinh",
    ),
    Source(Kind.PAGE, Page, lambda: Page.every.alive(), _page, "sb-trang"),
    Source(Kind.DOCUMENT, Document, lambda: Document.objects.alive(), _document, "sb-tai-lieu"),
]
BY_KIND = {source.kind: source for source in SOURCES}
# Nhóm hiện ở cột "Loại trang".
GROUPS = [
    ("thiet-bi", "Thiết bị, địa điểm", (Kind.DEVICE, Kind.SITE)),
    ("mang", "Sơ đồ, IP, cấu hình", (Kind.DIAGRAM, Kind.SUBNET, Kind.CONFIG)),
    ("quy-trinh", "Quy trình, kế hoạch, kịch bản", (Kind.PROCEDURE, Kind.PLAN, Kind.PLAYBOOK)),
    ("viec", "Việc đã ghi", (Kind.TASK,)),
    ("het-han", "Ngày hết hạn", (Kind.EXPIRY,)),
    ("su-co", "Sự cố, backup, bảo mật", (Kind.INCIDENT, Kind.BACKUP, Kind.FINDING)),
    ("trang", "Trang của anh", (Kind.PAGE,)),
    ("tai-lieu", "Tài liệu tải lên", (Kind.DOCUMENT,)),
]
