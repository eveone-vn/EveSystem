"""Những việc trợ lý xin làm được, mỗi việc có mức quyền ghi cứng ở đây.

AI chỉ nói tên công cụ kèm tham số. EveSystem kiểm tra tên, kiểu, mức quyền rồi tự làm, vì vậy
câu cài bẫy trong tài liệu, nhật ký không làm trợ lý vượt được bảng này. Không có công cụ gõ
lệnh tự do, xem mật khẩu, duyệt, đổi quyền, tắt nhật ký.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from django.db import IntegrityError, transaction
from django.db.models import TextChoices
from django.urls import reverse
from django.utils import timezone

from access import scope
from access.catalog import DELETE, EDIT, FULL, VIEW
from access.rights import NOWHERE, rights_of
from assistant.gather import MOST_READ, usable_playbooks
from audit.log import acting, record
from audit.models import AuditEvent
from brain.forms import PageForm
from brain.models import Kind, Page
from core.forms import nfc
from expiry.forms import ExpiryForm
from expiry.models import Expiry
from inventory.models import Site
from masking.mask import LABEL
from playbooks import content as contents
from playbooks.rules import Level as CommandLevel
from playbooks.rules import Platform, Refused
from runs import plan
from runs.models import Grant
from work.forms import NO_DEVICE, QuickForm
from work.models import StepsLeft, Task

from . import reading
from .models import Step

State = Step.State
MOST_PER_PAGE = 1500
CUT = "\n(phần sau đã cắt bớt)"
THROUGH = "qua trợ lý AI"


class Level(TextChoices):
    READ = "read", "Đọc"
    SMALL = "small", "Việc nhỏ"
    ASK = "ask", "Phải hỏi"
    FILL = "fill", "Chỉ điền sẵn"
    RUN = "run", "Chạy khi quyền đang mở"


class Wrong(Exception):
    """Không làm được. Chữ trong lỗi gửi lại cho AI sau khi che."""


class TooMuch(Exception):
    """Xin việc quá mức quyền. Bị từ chối, ghi vào nhật ký kiểm toán."""


class NeedsLook(Exception):
    """Còn trang người dùng chưa xem bản đã che."""

    def __init__(self, entries):
        super().__init__()
        self.entries = entries


@dataclass
class Outcome:
    """Kết quả một bước. text gửi lại cho AI nên đã che, phần còn lại hiện cho người dùng."""

    text: str
    title: str = ""
    facts: list = field(default_factory=list)
    url: str = ""
    # Phần cần để hoàn tác. Rỗng là không hoàn tác được.
    undo: dict = field(default_factory=dict)
    more: dict = field(default_factory=dict)
    pages: list = field(default_factory=list)
    closed: list = field(default_factory=list)
    from_outside: bool = False


# Kiểu tham số


@dataclass(frozen=True)
class Text:
    about: str
    most: int
    is_needed: bool = True

    @property
    def schema(self):
        return {"type": "string", "description": self.about, "maxLength": self.most}

    def clean(self, value, room):
        if not isinstance(value, str) or "\0" in value:
            raise Wrong("phải là chữ")
        value = room.reveal(nfc(value)).strip()
        if len(value) > self.most:
            raise Wrong(f"dài quá {self.most} chữ")
        if LABEL.search(value):
            raise Wrong("có chữ đã che mà EveSystem không giữ, viết lại không có chữ đó")
        return value


@dataclass(frozen=True)
class Choice:
    about: str
    values: tuple
    is_needed: bool = True

    @property
    def schema(self):
        return {"type": "string", "description": self.about, "enum": list(self.values)}

    def clean(self, value, room):
        if not isinstance(value, str) or value not in self.values:
            raise Wrong(f"chỉ nhận một trong: {', '.join(self.values)}")
        return value


@dataclass(frozen=True)
class Day:
    about: str
    is_needed: bool = True

    @property
    def schema(self):
        return {"type": "string", "description": f"{self.about}, dạng YYYY-MM-DD"}

    def clean(self, value, room):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            raise Wrong("phải là ngày dạng YYYY-MM-DD")
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise Wrong("không có ngày này") from None


@dataclass(frozen=True)
class PageKey:
    about: str
    kinds: tuple = ()
    is_needed: bool = True

    @property
    def schema(self):
        return {"type": "string", "description": self.about}

    def clean(self, value, room):
        found = reading.ENTRY_KEY.fullmatch(value) if isinstance(value, str) else None
        if not found or found[1] not in (self.kinds or Kind.values):
            raise Wrong("mã trang không đúng, tìm trước để lấy mã")
        return found[1], found[2], int(found[3] or 0)


@dataclass(frozen=True)
class Values:
    about: str
    is_needed: bool = True

    @property
    def schema(self):
        return {
            "type": "object",
            "description": self.about,
            "additionalProperties": {"type": "string"},
        }

    def clean(self, value, room):
        if not isinstance(value, dict) or len(value) > 20:
            raise Wrong("phải là các cặp tên ô, giá trị")
        text = Text("", 100)
        return {key: text.clean(item, room) for key, item in value.items()}


# Đọc


def _excerpt(room, masked, terms):
    """Đoạn quanh dòng khớp nhất. Dò trên tên thật, cắt trên bản đã che."""
    if len(masked) <= MOST_PER_PAGE:
        return masked
    best, at, spot = 0, 0, 0
    for line in masked.splitlines(keepends=True):
        plain = reading.words.fold(room.reveal(line))
        hits = [plain.find(term) for term in terms if term in plain]
        if len(hits) > best:
            best, spot = len(hits), at + len(line) * min(hits) // len(plain)
        at += len(line)
    start = max(0, spot - MOST_PER_PAGE // 3)
    return ("… " if start else "") + masked[start : start + MOST_PER_PAGE] + CUT


def _title(entry):
    return reading.link_of(entry)["title"]


def _read(room, entries, terms=()):
    """Chữ đã che của các trang. Có trang chưa xem thì dừng để hỏi người dùng."""
    refused = [entry for entry in entries if reading.key_of(entry) in room.chat.refused]
    entries = [entry for entry in entries if entry not in refused]
    if unseen := [entry for entry in entries if not room.desk.is_seen(entry)]:
        raise NeedsLook(unseen)
    parts, pages, left = [], [], MOST_READ - room.letters_read
    for entry in entries:
        if left < 300:
            parts.append("(đã đọc đủ chữ cho câu này, các trang còn lại chưa đọc)")
            break
        text = room.cover(room.desk.whole(entry))
        text = _excerpt(room, text, terms) if terms else text
        if len(text) > left:
            text = text[: left - len(CUT)] + CUT
        left -= len(text)
        parts.append(f"Mã trang: {reading.short_key(entry)}\n{text}")
        pages.append(reading.link_of(entry))
    if refused:
        parts.append(f"(người dùng không cho đọc {len(refused)} trang)")
    outside = any(entry.kind in reading.OUTSIDE for entry in entries)
    return "\n\n".join(parts), pages, outside


def _find(room, data):
    found = room.desk.find(data["cau"])
    closed = [entry for entry in found if room.desk.is_closed(entry)]
    text, pages, outside = _read(
        room, [entry for entry in found if entry not in closed], room.desk.terms(data["cau"])
    )
    return Outcome(
        text or "Không thấy trang nào khớp trong Second Brain",
        pages=pages,
        closed=[reading.link_of(entry) for entry in closed],
        from_outside=outside,
    )


def _open(room, data):
    entry = room.desk.open(*data["trang"])
    if entry is None:
        raise Wrong("Không có trang này")
    if room.desk.is_closed(entry):
        # AI chỉ biết là không có, người dùng thì thấy vì sao.
        return Outcome("Không có trang này", closed=[reading.link_of(entry)])
    text, pages, outside = _read(room, [entry])
    if (count := room.desk.parts(entry)) > 1:
        text += f"\n(phần {entry.part + 1} trên {count}, mã các phần đánh số từ 0)"
    return Outcome(text, pages=pages, from_outside=outside)


def _list(room, data):
    name, rows = reading.LISTS[data["loai"]][0], room.desk.rows(data["loai"])
    lines = rows[: reading.MOST_ROWS]
    if len(rows) > len(lines):
        lines.append(f"(còn {len(rows) - len(lines)} dòng chưa hiện)")
    return Outcome(room.cover("\n".join([f"{name}: {len(rows)}", *lines])))


def _status(room, data):
    device = None
    if "thiet_bi" in data:
        device = _device(room, data)
        if reading.closed_to_ai(Kind.DEVICE).filter(object_id=device.pk).exists():
            raise Wrong("Không có số liệu của thiết bị này")
    return Outcome(room.cover("\n".join(room.desk.status(device))))


# Việc nhỏ


def _device(room, data):
    device = room.desk.device(data["thiet_bi"])
    if device is None:
        raise Wrong(f"Không có đúng một thiết bị đang dùng tên {data['thiet_bi']}")
    return device


def _site(data):
    site = Site.objects.filter(name__iexact=data["dia_diem"]).first()
    if site is None:
        raise Wrong(f"Không có địa điểm tên {data['dia_diem']}")
    return site


def _place(room, data):
    """(thiết bị, địa điểm) theo tên AI đưa. Có thiết bị thì địa điểm đi theo thiết bị."""
    device = _device(room, data) if "thiet_bi" in data else None
    return device, _site(data) if "dia_diem" in data and not device else None


def _check(form):
    if form.is_valid():
        return
    said = [
        f"{form.fields[name].label}: {error}" if name in form.fields else error
        for name, errors in form.errors.items()
        for error in errors
    ]
    raise Wrong(". ".join(said))


def _fields_of(row):
    """Mọi trường của dòng, để biết từ lúc tạo tới lúc hoàn tác có ai sửa không."""
    row.refresh_from_db()
    return {f.attname: str(f.value_from_object(row)) for f in row._meta.concrete_fields}


def _where(device, site):
    return str(device or site or "Không gắn thiết bị")


def _new_note(room, data, is_sure):
    device, site = _place(room, data)
    values = {"title": data["tieu_de"], "body": data["noi_dung"], "summary": "Trợ lý viết"}
    values |= {"device": device and device.pk, "site": site and site.pk}
    form = PageForm(values, instance=Page(owner=room.user))
    _check(form)
    facts = [["Tiêu đề", form.cleaned_data["title"]], ["Nội dung", form.cleaned_data["body"]]]
    if device or site:
        facts.append(["Gắn với", _where(device, site)])
    outcome = Outcome("", f"Ghi chú {form.cleaned_data['title']}", facts)
    if is_sure:
        page = form.save(commit=False)
        page.save_version(room.user, "Trợ lý viết")
        outcome.text = f"Đã tạo ghi chú, mã trang page:{page.pk}"
        outcome.url = page.get_absolute_url()
        outcome.undo = {"pk": page.pk, "number": page.number}
    return outcome


TASKS = {
    "kiem_tra": Task.Kind.CHECK,
    "bao_tri": Task.Kind.MAINTENANCE,
    "sua_chua": Task.Kind.REPAIR,
    "ho_tro": Task.Kind.SUPPORT,
}
EXPIRIES = {
    "ban_quyen": Expiry.Kind.LICENSE,
    "ssl": Expiry.Kind.SSL,
    "ten_mien": Expiry.Kind.DOMAIN,
    "hop_dong": Expiry.Kind.CONTRACT,
}


def _new_task(room, data, is_sure):
    device, site = _place(room, data)
    values = {"kind": TASKS[data["loai"]], "title": data["noi_dung"], "day": data["han"]}
    values |= {"device": device.pk if device else NO_DEVICE, "site": site and site.pk}
    form = QuickForm(values, instance=Task(assignee=room.user, giver=room.user), by=room.user)
    _check(form)
    title = form.cleaned_data["title"]
    facts = [
        ["Nội dung", title],
        ["Loại", str(TASKS[data["loai"]].label)],
        ["Hạn", f"{data['han']:%d/%m/%Y}"],
        ["Ở đâu", _where(device, site)],
    ]
    outcome = Outcome("", f"Việc {title}", facts)
    if is_sure:
        task = form.save()
        outcome.text = f"Đã tạo việc, mã trang task:{task.pk}"
        outcome.url = task.get_absolute_url()
        outcome.undo = {"pk": task.pk, "was": _fields_of(task)}
    return outcome


def _new_expiry(room, data, is_sure):
    device, site = _place(room, data)
    values = {"name": data["ten"], "kind": EXPIRIES[data["loai"]], "expires_on": data["ngay"]}
    values |= {"device": device.pk if device else NO_DEVICE, "site": site and site.pk}
    form = ExpiryForm(values | {"note": data.get("ghi_chu", "")}, instance=Expiry())
    _check(form)
    name = form.cleaned_data["name"]
    facts = [
        ["Tên mục", name],
        ["Loại", str(EXPIRIES[data["loai"]].label)],
        ["Hết hạn", f"{data['ngay']:%d/%m/%Y}"],
        ["Của", str(device or site or "Toàn công ty")],
    ]
    if data.get("ghi_chu"):
        facts.append(["Ghi chú", data["ghi_chu"]])
    outcome = Outcome("", f"Nhắc hạn {name}", facts)
    if is_sure:
        expiry = form.save()
        outcome.text = f"Đã thêm nhắc hạn, mã trang expiry:{expiry.pk}"
        outcome.url = reverse("het-han-sua", args=[expiry.pk])
        outcome.undo = {"pk": expiry.pk, "was": _fields_of(expiry)}
    return outcome


# Phải hỏi từng lần


def _own_row(rows, key, what):
    kind, pk, _ = key
    if reading.closed_to_ai(kind).filter(object_id=pk).exists():
        raise Wrong(f"Không có {what} này")
    row = rows.select_for_update(of=("self",)).filter(pk=int(pk)).first() if pk.isdigit() else None
    if row is None:
        raise Wrong(f"Không có {what} này")
    return row


def _same_as_shown(room, number):
    """Trang đổi sau khi thẻ hỏi hiện ra thì điều người dùng đồng ý không còn đúng nữa."""
    if room.shown.get("number", number) != number:
        raise Wrong("Trang vừa được sửa ở nơi khác, đọc lại rồi hãy đề nghị sửa")


def _edit_note(room, data, is_sure):
    page = _own_row(Page.every.seen_by(room.user).alive(), data["trang"], "ghi chú")
    _same_as_shown(room, page.number)
    old, new, before = data.get("doan_cu", ""), data.get("doan_moi", ""), page.body
    if not old and not new:
        raise Wrong("Chưa có đoạn nào để sửa")
    if old and page.body.count(old) != 1:
        raise Wrong("doan_cu phải chép đúng một đoạn chỉ có một lần trong ghi chú")
    body = page.body.replace(old, new) if old else f"{page.body.rstrip()}\n\n{new}"
    values = {"title": page.title, "body": body, "device": page.device_id, "site": page.site_id}
    form = PageForm(values, instance=page)
    _check(form)
    facts = [["Bỏ đoạn", old]] if old else []
    facts += [["Thay bằng" if old else "Thêm vào cuối", new]] if new else []
    outcome = Outcome("", f"Ghi chú {page.title}", facts, page.get_absolute_url())
    outcome.more = {"number": page.number}
    if is_sure:
        form.save(commit=False).save_version(room.user, "Trợ lý sửa")
        outcome.text = f"Đã sửa ghi chú page:{page.pk}"
        outcome.undo = {"pk": page.pk, "number": page.number, "body": before}
    return outcome


def _remove_note(room, data, is_sure):
    page = _own_row(Page.every.seen_by(room.user).alive(), data["trang"], "ghi chú")
    _same_as_shown(room, page.number)
    facts = [["Sau khi xoá", "Lấy lại được trong 30 ngày, ở mục Đã xoá"]]
    outcome = Outcome("", f"Ghi chú {page.title}", facts, page.get_absolute_url())
    outcome.more = {"number": page.number}
    if is_sure:
        page.deleted_at = timezone.now()
        page.save()
        outcome.text, outcome.url = "Đã xoá ghi chú, lấy lại được trong 30 ngày", ""
        outcome.undo = {"pk": page.pk, "number": page.number}
    return outcome


def _close_task(room, data, is_sure):
    task = _own_row(Task.objects.filter(closed_at=None), data["trang"], "việc chưa xong")
    if room.user.pk not in (task.assignee_id, task.giver_id):
        if rights_of(room.user).level("cv", task.site_id or NOWHERE) < FULL:
            raise Wrong("Việc này của người khác, người hỏi không chốt được")
    task.result = "\n".join(filter(None, (task.result, data["ket_qua"])))
    if len(task.result) > Task._meta.get_field("result").max_length:
        raise Wrong("Kết quả dài quá 4.000 ký tự")
    if task.steps.filter(required=True, done_at=None).exists():
        raise Wrong(str(StepsLeft(task.steps.filter(required=True, done_at=None).count())))
    facts = [["Kết quả", task.result], ["Lưu ý", "Chốt rồi thì không mở lại, không sửa được"]]
    outcome = Outcome("", f"Việc {task.title}", facts, task.get_absolute_url())
    if is_sure:
        task.close(room.user)
        outcome.more = {"task": task.pk}
        outcome.text = f"Đã chốt việc task:{task.pk}"
    return outcome


# Chỉ điền sẵn


def _playbook(data):
    kind, pk, _ = data["kich_ban"]
    version = usable_playbooks().get(int(pk)) if pk.isdigit() else None
    if version is None or reading.closed_to_ai(kind).filter(object_id=pk).exists():
        raise Wrong("Không có kịch bản này trong danh sách đã duyệt")
    return version


def _values(version, data):
    """(giá trị đúng dạng, {ô: tên ô}). Ô chưa điền thì chưa phải là sai."""
    raw, names = data.get("gia_tri", {}), {f["key"]: f["label"] for f in version.content["inputs"]}
    if extra := set(raw) - set(names):
        raise Wrong(f"Kịch bản không có ô {', '.join(sorted(extra))[:100]}")
    values, errors = contents.clean_values(version.content, raw)
    if wrong := [f"{key}: {errors[key]}" for key in raw if key in errors]:
        raise Wrong(". ".join(wrong))
    return values, names


def _fill(room, data):
    version = _playbook(data)
    values, names = _values(version, data)
    facts = [[names[key], text] for key, text in values.items()]
    facts += [[label, "Chưa có, anh điền"] for key, label in names.items() if key not in values]
    return Outcome(
        "Đã điền sẵn kịch bản cho người dùng xem. Chưa chạy, không tự chạy được.",
        version.content["name"],
        facts,
        reverse("kich-ban", args=[version.playbook_id]),
        more={
            "playbook": version.playbook_id,
            "values": values,
            "level": version.level,
            "is_change": version.level != CommandLevel.READ,
        },
    )


# Chạy kịch bản chỉ đọc. Ở đây chỉ ghi yêu cầu, bộ chạy lệnh kiểm tra lại từ đầu: quyền còn mở
# không, chữ ký của quyền, mã băm kịch bản, từng dòng lệnh. Lệnh thay đổi cần chữ ký của container
# cong nên có ghi yêu cầu từ đây cũng không chạy được.

RUN_TOOL = "chay_kich_ban_xem"
MOST_DEVICES, MOST_RUNS = 5, 3


def _picked(room, version, names):
    """Những thiết bị kịch bản này chạy được lệnh đọc, theo đúng tên AI đưa."""
    devices = {}
    for name in filter(None, (part.strip() for part in names.split(","))):
        device = _device(room, {"thiet_bi": name})
        if reading.closed_to_ai(Kind.DEVICE).filter(object_id=device.pk).exists():
            raise Wrong(f"Không có số liệu của {device}")
        devices[device.pk] = device
    if not devices or len(devices) > MOST_DEVICES:
        raise Wrong(f"Mỗi lần chạy trên 1 tới {MOST_DEVICES} thiết bị")
    platforms = contents.platforms(version.content)
    found = {c.device.pk: c for c in plan.choices(platforms, CommandLevel.READ, only=devices)}
    for pk, device in devices.items():
        if pk not in found:
            raise Wrong(f"Kịch bản không có bước cho {device}")
        if found[pk].platform == Platform.AD:
            raise Wrong(f"{device} phải nhập mật khẩu mỗi lần nên người dùng tự chạy")
        if found[pk].refusal:
            raise Wrong(f"{device}: {found[pk].refusal}")
    return [found[pk] for pk in devices]


def _grant_for(user, picked):
    wanted = {choice.device.pk for choice in picked}
    for grant in Grant.objects.open().filter(user=user).prefetch_related("devices"):
        if wanted <= {device.pk for device in grant.devices.all()}:
            return grant
    return None


def _run(room, data):
    version = _playbook(data)
    if version.level != CommandLevel.READ:
        raise TooMuch("kịch bản này có lệnh thay đổi")
    values, names = _values(version, data)
    if missing := [key for key in names if key not in values]:
        raise Wrong(f"Thiếu giá trị của ô {', '.join(missing)}")
    asked = room.turn.steps.filter(name=RUN_TOOL)
    if sum("run" in step.result for step in asked) >= MOST_RUNS:
        raise Wrong(f"Mỗi câu chỉ chạy tối đa {MOST_RUNS} lần")
    picked = _picked(room, version, data["thiet_bi"])
    on = ", ".join(choice.device.name for choice in picked)
    grant = _grant_for(room.user, picked)
    if grant is None:
        outcome = _fill(room, data)
        outcome.facts.append(["Thiết bị", on])
        outcome.more["no_grant"] = True
        outcome.text = (
            "Chưa chạy, vì chưa có phiên cấp quyền đang mở cho thiết bị này. "
            "Đã điền sẵn để người dùng tự xem, tự duyệt."
        )
        return outcome
    try:
        devices = [(choice.device, choice.platform) for choice in picked]
        run = plan.ask(version, values, devices, user=room.user, grant=grant, from_ai=True)
    except Refused as problem:
        raise Wrong(problem.message) from None
    record(AuditEvent.Action.RUN, f"Chạy kịch bản chỉ đọc {version} trên {on}", obj=run)
    return Outcome(
        "Đang chạy trên thiết bị",
        version.content["name"],
        [[names[key], text] for key, text in values.items()] + [["Thiết bị", on]],
        run.get_absolute_url(),
        more={"run": str(run.pk)},
    )


# Hoàn tác: chỉ khi từ lúc trợ lý làm tới giờ chưa ai sửa thêm.

CHANGED = "Mục này đã được sửa thêm nên không tự hoàn tác. Mở ra để sửa tay"


def _undo_new_page(user, undo):
    page = Page.every.seen_by(user).alive().select_for_update().filter(pk=undo["pk"]).first()
    if page is None or page.number != undo["number"]:
        raise Wrong(CHANGED)
    page.deleted_at = timezone.now()
    page.save()


def _undo_edit(user, undo):
    page = Page.every.seen_by(user).alive().select_for_update().filter(pk=undo["pk"]).first()
    if page is None or page.number != undo["number"]:
        raise Wrong(CHANGED)
    page.body = undo["body"]
    page.save_version(user, "Hoàn tác phần trợ lý sửa")


def _undo_remove(user, undo):
    page = Page.every.seen_by(user).trash().select_for_update().filter(pk=undo["pk"]).first()
    if page is None:
        raise Wrong("Ghi chú không còn trong mục Đã xoá")
    page.deleted_at = None
    page.save()


def _undo_new_row(model):
    def undo_it(user, undo):
        row = model.objects.select_for_update().filter(pk=undo["pk"]).first()
        if row is None or _fields_of(row) != undo["was"]:
            raise Wrong(CHANGED)
        if model is Task and (row.steps.exists() or row.notes.exists() or row.photos.exists()):
            raise Wrong(CHANGED)
        row.delete()

    return undo_it


@dataclass(frozen=True)
class Tool:
    level: Level
    # Chữ hiện cho người dùng, trước tên của thứ bị đổi.
    label: str
    about: str
    fields: dict
    run: Callable
    undo: Callable | None = None
    # (chức năng, mức) người hỏi phải có.
    need: tuple = ("tl", EDIT)

    @property
    def schema(self):
        return {
            "type": "object",
            "properties": {name: kind.schema for name, kind in self.fields.items()},
            "required": [name for name, kind in self.fields.items() if kind.is_needed],
            "additionalProperties": False,
        }


_DEVICE = Text("Tên thiết bị, chép đúng nhãn đã thấy. Bỏ ra nếu không gắn", 100, False)
_SITE = Text("Tên địa điểm, chép đúng nhãn đã thấy. Bỏ ra nếu không gắn", 100, False)
TOOLS = {
    "tim": Tool(
        Level.READ,
        "Tìm",
        "Tìm trong Second Brain: thiết bị, quy trình, việc đã ghi, sự cố, ghi chú, tài liệu.",
        {"cau": Text("Vài từ khoá chính, không viết cả câu", 200)},
        _find,
        need=("sb", VIEW),
    ),
    "doc_trang": Tool(
        Level.READ,
        "Đọc trang",
        "Đọc một trang theo mã trang đã thấy.",
        {"trang": PageKey("Mã trang, ví dụ device:12 hoặc document:…:3")},
        _open,
        need=("sb", VIEW),
    ),
    "liet_ke": Tool(
        Level.READ,
        "Xem danh sách",
        "Danh sách số liệu, trạng thái hiện tại. Không có nội dung chữ, cần thì đọc từng trang. "
        + ". ".join(f"{name}: {about}" for name, (about, _) in reading.LISTS.items()),
        {"loai": Choice("Danh sách cần xem", tuple(reading.LISTS))},
        _list,
    ),
    "tinh_trang": Tool(
        Level.READ,
        "Xem tình trạng",
        "Tình trạng lúc này của cả hệ thống, hoặc của một thiết bị.",
        {"thiet_bi": Text("Tên thiết bị. Bỏ ra thì xem cả hệ thống", 100, False)},
        _status,
    ),
    "tao_ghi_chu": Tool(
        Level.SMALL,
        "Tạo ghi chú",
        "Viết một ghi chú mới trong Second Brain.",
        {
            "tieu_de": Text("Tiêu đề, không trùng ghi chú khác", 150),
            "noi_dung": Text("Nội dung, đầu dòng # là tiêu đề, - là danh sách", 20_000),
            "thiet_bi": _DEVICE,
            "dia_diem": _SITE,
        },
        _new_note,
        _undo_new_page,
        need=("sb", EDIT),
    ),
    "tao_viec": Tool(
        Level.SMALL,
        "Tạo việc",
        "Tạo một việc cần làm, giao cho người đang hỏi.",
        {
            "noi_dung": Text("Việc cần làm, một câu", 200),
            "loai": Choice("Loại việc", tuple(TASKS)),
            "han": Day("Hạn làm"),
            "thiet_bi": _DEVICE,
            "dia_diem": _SITE,
        },
        _new_task,
        _undo_new_row(Task),
        need=("cv", EDIT),
    ),
    "nhac_han": Tool(
        Level.SMALL,
        "Thêm nhắc hạn",
        "Thêm một mục có ngày hết hạn để EveSystem nhắc trước.",
        {
            "ten": Text("Tên mục", 150),
            "loai": Choice("Loại", tuple(EXPIRIES)),
            "ngay": Day("Ngày hết hạn"),
            "thiet_bi": _DEVICE,
            "dia_diem": _SITE,
            "ghi_chu": Text("Ghi chú thêm", 2000, False),
        },
        _new_expiry,
        _undo_new_row(Expiry),
        need=("hh", EDIT),
    ),
    "sua_ghi_chu": Tool(
        Level.ASK,
        "Sửa ghi chú",
        "Đề nghị sửa một đoạn của ghi chú. Người dùng xem, đồng ý rồi mới sửa.",
        {
            "trang": PageKey("Mã trang, dạng page:12", (Kind.PAGE,)),
            "doan_cu": Text("Chép đúng đoạn cần thay. Bỏ ra để thêm vào cuối", 20_000, False),
            "doan_moi": Text("Đoạn mới. Bỏ ra để xoá đoạn cũ", 20_000, False),
        },
        _edit_note,
        _undo_edit,
        need=("sb", EDIT),
    ),
    "xoa_ghi_chu": Tool(
        Level.ASK,
        "Xoá ghi chú",
        "Đề nghị xoá một ghi chú. Người dùng đồng ý rồi mới xoá.",
        {"trang": PageKey("Mã trang, dạng page:12", (Kind.PAGE,))},
        _remove_note,
        _undo_remove,
        need=("sb", DELETE),
    ),
    "dong_viec": Tool(
        Level.ASK,
        "Chốt việc",
        "Đề nghị chốt một việc đã làm xong. Người dùng đồng ý rồi mới chốt.",
        {
            "trang": PageKey("Mã trang, dạng task:12", (Kind.TASK,)),
            "ket_qua": Text("Kết quả đã làm, chỉ ghi điều người dùng đã nói", 2000),
        },
        _close_task,
        need=("cv", EDIT),
    ),
    "dien_san_kich_ban": Tool(
        Level.FILL,
        "Điền sẵn kịch bản",
        "Điền sẵn một kịch bản lệnh đã duyệt để người dùng tự xem, tự duyệt. Không chạy lệnh.",
        {
            "kich_ban": PageKey("Mã kịch bản, dạng playbook:3", (Kind.PLAYBOOK,)),
            "gia_tri": Values("Giá trị từng ô, theo tên ô trong danh sách kịch bản", False),
        },
        _fill,
        need=("cl", VIEW),
    ),
    RUN_TOOL: Tool(
        Level.RUN,
        "Chạy kịch bản chỉ đọc",
        "Chạy một kịch bản đã duyệt mức Chỉ đọc trên thiết bị rồi lấy kết quả. Người dùng chưa mở "
        "quyền thì chỉ điền sẵn. Kịch bản có lệnh thay đổi thì bị từ chối.",
        {
            "kich_ban": PageKey("Mã kịch bản, dạng playbook:3", (Kind.PLAYBOOK,)),
            "thiet_bi": Text(
                f"Tên thiết bị, nhiều thì cách nhau bằng dấu phẩy, tối đa {MOST_DEVICES}", 600
            ),
            "gia_tri": Values("Giá trị từng ô, theo tên ô trong danh sách kịch bản", False),
        },
        _run,
        need=("cl", EDIT),
    ),
}


def may_use(tool, user):
    part, level = tool.need
    return rights_of(user).level(part) >= level


def offered(is_planning, user):
    """Công cụ báo cho AI biết. Chế độ lập kế hoạch chỉ có phần đọc."""
    return [
        {"name": name, "description": tool.about, "parameters": tool.schema}
        for name, tool in TOOLS.items()
        if (tool.level == Level.READ or not is_planning) and may_use(tool, user)
    ]


def _arguments(tool, text, room):
    """Tham số đúng kiểu, đúng tên. Sai một chỗ là bỏ cả lần xin, không tự sửa giúp."""
    try:
        raw = json.loads(text or "{}")
    except ValueError:
        raise Wrong("Tham số không phải JSON") from None
    if not isinstance(raw, dict):
        raise Wrong("Tham số phải là một đối tượng JSON")
    if extra := set(raw) - set(tool.fields):
        raise Wrong(f"Không có tham số {', '.join(sorted(extra))[:100]}")
    data = {}
    for name, kind in tool.fields.items():
        value = raw.get(name)
        if value is None or value == "":
            if kind.is_needed:
                raise Wrong(f"Thiếu {name}")
            continue
        try:
            data[name] = kind.clean(value, room)
        except Wrong as problem:
            raise Wrong(f"{name}: {problem}") from None
    return data


def _refuse(room, step, why):
    """Xin quá quyền thì ghi nhật ký. Tên do AI đặt nên chỉ giữ chữ, số."""
    name = re.sub(r"[^A-Za-z0-9_-]", "?", step.name)[:60]
    with acting(room.user, THROUGH):
        record(AuditEvent.Action.BLOCKED, f"Trợ lý AI xin {name}: {why}", obj=room.chat)
    step.state = State.REFUSED
    step.output = f"Bị từ chối: {why}"


def _finish(room, step, outcome):
    step.output = outcome.text
    step.pages, step.closed = outcome.pages, outcome.closed
    step.result = {
        "title": outcome.title,
        "facts": outcome.facts,
        "url": outcome.url,
        "undo": outcome.undo,
        **outcome.more,
    }
    room.chat.read_outside |= outcome.from_outside


def _covered(room, said):
    try:
        return room.cover(said)
    except Wrong as problem:
        return str(problem)


def handle(room, step, is_sure=False):
    """Làm một bước. Gọi trong transaction, is_sure là người dùng vừa bấm Đồng ý ở bước này."""
    tool = TOOLS.get(step.name)
    if tool is None:
        return _refuse(room, step, "không có công cụ này")
    if room.turn.is_planning and tool.level != Level.READ:
        return _refuse(room, step, "đang ở chế độ chỉ lập kế hoạch")
    if not may_use(tool, room.user):
        return _refuse(room, step, "người hỏi không có quyền làm việc này")
    room.shown = step.result if is_sure else {}
    rights = rights_of(room.user)
    try:
        # Chỉ thấy, chỉ ghi được ở các chi nhánh người hỏi có đủ quyền cho đúng việc này.
        with (
            scope.only(rights.sites(*tool.need), rights),
            transaction.atomic(),
            acting(room.user, THROUGH),
        ):
            data = _arguments(tool, step.arguments, room)
            if tool.level in (Level.READ, Level.FILL):
                outcome, step.state = tool.run(room, data), State.DONE
            elif tool.level == Level.RUN:
                outcome = tool.run(room, data)
                step.state = State.RUN if "run" in outcome.more else State.DONE
            else:
                may = is_sure or tool.level == Level.SMALL and not room.chat.read_outside
                outcome = tool.run(room, data, may)
                step.state = State.DONE if may else State.ASK
            _finish(room, step, outcome)
    except NeedsLook as look:
        step.state = State.LOOK
        step.result = {"look": [reading.link_of(entry) for entry in look.entries]}
    except TooMuch as problem:
        _refuse(room, step, str(problem))
    except (Wrong, IntegrityError) as problem:
        said = str(problem) if isinstance(problem, Wrong) else "Vừa có mục trùng tên"
        step.state, step.result = State.WRONG, {"error": said}
        step.output = f"Không làm được: {_covered(room, said)}"


def undo(user, step):
    """Trả lại như trước khi trợ lý làm. Raise Wrong khi không còn làm được."""
    tool = TOOLS.get(step.name)
    if step.state != State.DONE or tool is None or not step.result.get("undo"):
        raise Wrong("Bước này không hoàn tác được")
    try:
        rights = rights_of(user)
        with (
            scope.only(rights.sites(*tool.need), rights),
            transaction.atomic(),
            acting(user, THROUGH),
        ):
            tool.undo(user, step.result["undo"])
    except IntegrityError:
        raise Wrong("Đã có mục khác trùng tên, đổi tên mục đó trước") from None
    step.state = State.UNDONE
