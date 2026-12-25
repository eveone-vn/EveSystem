"""Lấy phần dữ liệu cần cho từng việc rồi che. Trang đánh dấu "Không gửi AI" thì bỏ hẳn."""

import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.text import Truncator

from assess.study import Study
from brain import index, words
from brain.models import Entry, Kind, Page, closed_to_ai
from brain.sources import BY_KIND
from diagram import advice, graphs
from inventory.models import Device, Site
from masking.mask import Masker
from monitor import tuning
from monitor.prometheus import PrometheusDown
from playbooks import content as contents
from playbooks.inputs import InputType
from playbooks.models import PlaybookVersion
from reports import briefs
from reports.models import IncidentBrief
from work.models import Task

from . import prompts
from .models import Ask, Job

# Phần trích từ Second Brain cho một câu hỏi.
MOST_READ = 6000
MOST_PINNED = 2000
MOST_PER_PAGE = 1500
# So với trang khớp nhất.
CLOSE_ENOUGH = 0.5
# Trần cho mọi việc. Dài hơn thì cắt, có ghi rõ là đã cắt.
MOST_DATA = 24_000
CUT = "\n(phần sau đã cắt bớt)"
HISTORY = 8
# Thay cho chữ anh tự chọn che thêm. Chữ đó không được lưu ở đâu nữa.
HIDDEN = "(đã che)"
_FENCE = re.compile(r"<\s*/?\s*du-lieu", re.IGNORECASE)

# Từ hay gặp trong câu hỏi mà không giúp tìm ra trang nào.
NOISE = set(
    "ai anh bao bi bang cac cach cai can chi cho co con cua da dau day de den di do dung duoc em"
    " gi giup hay hien hoi khi khong la lai lam lan len mot nao nay neu nhieu nhu nhung o ra roi"
    " sao se tai the thi tim toi tren trong truoc tu va vao ve vi viec voi xem".split()
)


class NotAllowed(Exception):
    """Không lập được câu hỏi, chữ trong lỗi hiện thẳng cho người dùng."""


def cut(text, limit):
    return text if len(text) <= limit else text[: limit - len(CUT)].rstrip() + CUT


def unfence(text):
    """Chữ trong dữ liệu không được tự đóng phần <du-lieu> để giả làm lời dặn."""
    return _FENCE.sub("(du-lieu", text)


def known_names():
    """Tên có trong danh mục, để che cả khi không đứng cạnh từ khoá nào."""
    devices = list(Device.objects.values_list("name", "serial"))
    sites = [value for row in Site.objects.values_list("name", "address") for value in row]
    people = [
        value
        for user in get_user_model().objects.all()
        for value in (user.get_username(), user.get_full_name())
    ]
    return {
        "THIETBI": [name for name, _ in devices],
        "SERIAL": [serial for _, serial in devices if serial],
        "DIADIEM": [value for value in sites if value],
        "NGUOI": [value for value in people if value],
    }


def cover(ask):
    """Che lại từ đầu từ chữ gốc. Chữ gốc cũng bỏ luôn mật khẩu, khoá trước khi lưu."""
    masker = Masker(known=known_names())
    question, data = masker.mask(unfence(ask.question)), masker.mask(unfence(ask.data))
    ask.masked_question, ask.masked_data = question.text, data.text
    ask.question, ask.data = masker.reveal(question.text), masker.reveal(data.text)
    ask.labels = masker.labels
    ask.hidden = question.hidden + data.hidden + ask.data.count(HIDDEN) + ask.question.count(HIDDEN)
    ask.is_blocked = question.blocked or data.blocked


def hide_more(ask, text):
    """Che thêm một đoạn anh chỉ ra. Trả về số chỗ đã thay."""
    rule = re.compile(re.escape(text), re.IGNORECASE)
    ask.question, first = rule.subn(HIDDEN, ask.question)
    ask.data, second = rule.subn(HIDDEN, ask.data)
    ask.title = rule.sub(HIDDEN, ask.title)
    return first + second


def source(kind, pk, user=None):
    """Dòng gốc, cùng nội dung như trên Second Brain. Trang riêng thì chỉ chủ của nó lấy được."""
    if closed_to_ai(kind).filter(object_id=str(pk)).exists():
        raise NotAllowed(
            "Trang này đang đánh dấu Không gửi cho AI. Bỏ dấu trong Second Brain trước"
        )
    row = BY_KIND[kind].rows().filter(pk=pk).first()
    if getattr(row, "owner_id", None) not in (None, user and user.pk):
        row = None
    drafts = list(BY_KIND[kind].build(row)) if row else []
    if not drafts:
        raise NotAllowed("Không còn nội dung này")
    text = "\n".join(filter(None, (f"{d.label}\n{d.body}".strip() for d in drafts)))
    return row, drafts[0].title, text


def _link(kind, pk, title):
    return {"kind": str(kind), "id": str(pk), "title": title}


def _page(kind, title, text):
    return f"Trang: {title} ({Kind(kind).label})\n{text}"


def _history(device_id, skip):
    """Việc, sự cố gần đây của cùng thiết bị."""
    entries = index.allowed_for_ai(
        Entry.objects.filter(device_id=device_id, kind__in=[Kind.TASK, Kind.INCIDENT], part=0)
    )
    entries = entries.exclude(kind=skip[0], object_id=str(skip[1])).order_by(index.NEWEST, "id")
    return list(entries[:HISTORY])


def _new(job, title, question, data="", platform="", **more):
    # Tiêu đề không gửi đi nhưng vẫn không được lưu mật khẩu. Che trước rồi mới cắt ngắn.
    masker = Masker()
    title = masker.reveal(masker.mask(title).text)
    ask = Ask(
        job=job,
        title=Truncator(title).chars(100),
        question=question,
        data=cut(data, MOST_DATA),
        rules=prompts.rules(job, platform),
        platform=platform,
        **more,
    )
    cover(ask)
    return ask


def from_source(job, kind, pk):
    """Giải thích, gợi ý kịch bản từ một sự cố, một phát hiện có sẵn."""
    row, title, text = source(kind, pk)
    parts, sources = [_page(kind, title, text)], [_link(kind, pk, title)]
    if kind == Kind.INCIDENT and row.device_id:
        for entry in _history(row.device_id, (kind, pk)):
            parts.append(_page(entry.kind, entry.title, cut(entry.body, MOST_PER_PAGE)))
            sources.append(_link(entry.kind, entry.object_id, entry.title))
    question = {
        Job.EXPLAIN: "Giải thích giúp anh trang đầu tiên trong dữ liệu, các trang sau là lịch sử.",
        Job.FINDING: "Giải thích giúp anh phát hiện bảo mật này.",
        Job.SUGGEST: "Có kịch bản nào dùng được cho tình huống này không?",
    }[job]
    data = "\n\n".join(parts)
    if job == Job.SUGGEST:
        data = _catalogue() + "\n\nTình huống:\n" + data
    return _new(job, title, question, data, origin_kind=kind, origin_id=str(pk), sources=sources)


def brief(pk, user):
    """Viết bản tóm tắt sự cố từ dòng thời gian, bản đang có, lịch sử của thiết bị."""
    row, title, text = source(Kind.INCIDENT, pk)
    saved = IncidentBrief.objects.filter(incident=row).first()
    texts = briefs.first_draft(row, user)
    if saved:
        texts |= {name: getattr(saved, name) for name in texts}
    draft = [f"{label}:\n{texts[name] or '(chưa ghi)'}" for name, label in IncidentBrief.PARTS]
    parts = [_page(Kind.INCIDENT, title, text), "Bản đang có:\n" + "\n\n".join(draft)]
    sources = [_link(Kind.INCIDENT, pk, title)]
    if row.device_id:
        for entry in _history(row.device_id, (Kind.INCIDENT, pk)):
            parts.append(_page(entry.kind, entry.title, cut(entry.body, MOST_PER_PAGE)))
            sources.append(_link(entry.kind, entry.object_id, entry.title))
    return _new(
        Job.BRIEF,
        f"Tóm tắt: {title}",
        "Viết giúp anh bản tóm tắt cho sự cố ở trang đầu tiên.",
        "\n\n".join(parts),
        origin_kind=Kind.INCIDENT,
        origin_id=str(pk),
        sources=sources,
    )


def _site_for_ai(site_id):
    site = Site.objects.filter(pk=site_id).first()
    if site is None:
        raise NotAllowed("Không còn địa điểm này")
    if closed_to_ai(Kind.DIAGRAM).filter(object_id=str(site_id)).exists():
        raise NotAllowed(
            "Sơ đồ này đang đánh dấu Không gửi cho AI. Bỏ dấu trong Second Brain trước"
        )
    return site


def diagram(site_id):
    """Nút, đường nối trên sơ đồ mạng của một địa điểm. Không gửi IP nào."""
    site = _site_for_ai(site_id)
    net = graphs.network(site)
    if len(net.devices) < advice.FEWEST:
        raise NotAllowed(f"Cần ít nhất {advice.FEWEST} thiết bị trên sơ đồ thì mới có gì để gợi ý")
    data = advice.describe(net)
    if len(data) > MOST_DATA:
        raise NotAllowed("Sơ đồ quá lớn để AI đọc hết trong một lần")
    question = "Xem giúp anh sơ đồ này, nên bố trí lại chỗ nào?"
    return _new(
        Job.LAYOUT,
        f"Gợi ý bố trí sơ đồ {site.name}",
        question,
        data,
        origin_kind=Kind.DIAGRAM,
        origin_id=str(site_id),
        sources=[_link(Kind.DIAGRAM, site_id, f"Sơ đồ mạng {site.name}")],
    )


def assessment(site_id):
    """Kết quả chấm, phương án đang chọn của một địa điểm. Điểm đã tính xong, AI chỉ viết lại."""
    site = _site_for_ai(site_id)
    study = Study(site)
    # Mã trong bảng dấu là chữ, đọc ra trước rồi mới so được với mã thiết bị.
    closed = list(closed_to_ai(Kind.DEVICE).values_list("object_id", flat=True))
    blocked = Device.objects.filter(pk__in=closed)
    blocked = [name.casefold() for name in blocked.values_list("name", flat=True)]

    def safe(text):
        return "(không gửi)" if any(name in text.casefold() for name in blocked) else text

    now, after = study.now, study.after
    lines = [
        f"Địa điểm: {site.name}",
        f"Điểm hiện tại: {now.points} trên 100, xếp loại {now.grade}",
        f"Điểm khi làm xong phương án {study.choice.get_tier_display()}: {after.points}",
        f"Mục bắt buộc chưa đạt hoặc chưa rõ: {len(now.must_left)}",
    ]
    for group in now.groups:
        lines.append(f"\nNhóm {group.name}, đạt {group.good} trên {group.total}:")
        lines += [
            f"- {row.criterion.title}: {row.label}. {safe(row.found.text)}" for row in group.results
        ]
    for stage in study.stages:
        lines.append(f"\n{stage.name}, xong chặng này được {stage.points} điểm:")
        lines += [f"- {safe(item.title)}. {safe(item.why)}" for item in stage.items]
    return _new(
        Job.ASSESS,
        f"Tóm tắt đánh giá hệ thống {site.name}",
        "Viết giúp anh bản tóm tắt đánh giá hệ thống để trình quản lý.",
        "\n".join(lines),
        origin_kind=Kind.DIAGRAM,
        origin_id=str(site_id),
        sources=[_link(Kind.DIAGRAM, site_id, f"Sơ đồ mạng {site.name}")],
    )


def pace(device_id=None):
    """Chu kỳ đọc của một thiết bị, hoặc của mọi thiết bị đang chập chờn. Không gửi IP nào."""
    monitors = tuning.monitors_of(device_id)
    blocked = set(closed_to_ai(Kind.DEVICE).values_list("object_id", flat=True))
    monitors = [row for row in monitors if str(row.device_id) not in blocked]
    if not monitors:
        raise NotAllowed("Thiết bị chưa bật giám sát hoặc đang đánh dấu Không gửi cho AI")
    try:
        health, found = tuning.shaky(monitors)
    except PrometheusDown:
        raise NotAllowed("Chưa hỏi được số liệu, thử lại sau ít phút") from None
    if device_id:
        found = monitors
    if not found:
        raise NotAllowed(f"{tuning.DAYS} ngày qua không có thiết bị nào đọc chập chờn")
    name = found[0].device.name if device_id else f"{len(found)} thiết bị đọc chập chờn"
    origin = {"origin_kind": Kind.DEVICE, "origin_id": str(device_id)} if device_id else {}
    return _new(
        Job.PACE,
        f"Đề xuất chu kỳ đọc: {name}",
        "Đề xuất giúp anh chu kỳ đọc cho các thiết bị này.",
        tuning.describe(found, health),
        sources=[_link(Kind.DEVICE, row.device_id, row.device.name) for row in found],
        **origin,
    )


def usable_playbooks():
    """Bản đã duyệt, đang chạy được của từng kịch bản, theo mã kịch bản."""
    versions = PlaybookVersion.objects.select_related("playbook").exclude(approved_at=None)
    return {v.playbook_id: v for v in versions.order_by("number") if not v.refusal()}


def _catalogue():
    found = usable_playbooks()
    if not found:
        raise NotAllowed("Chưa có kịch bản nào đã duyệt để gợi ý. Vào Chạy lệnh để soạn, duyệt")
    blocked = set(closed_to_ai(Kind.PLAYBOOK).values_list("object_id", flat=True))
    lines = []
    for pk, version in found.items():
        if str(pk) in blocked:
            continue
        content = version.content
        used_for = ", ".join(p.label for p in contents.platforms(content))
        lines.append(
            f"Mã {pk}: {content['name']}. {content['summary']} "
            f"Mức: {version.get_level_display()}. Dùng cho: {used_for}."
        )
        for field in content["inputs"]:
            kind = InputType(field["type"]).label
            choices = f": {', '.join(field['choices'])}" if field["choices"] else ""
            lines.append(f"  Ô {field['key']}: {field['label']} ({kind}{choices})")
    return "Danh sách kịch bản:\n" + "\n".join(lines)


def pasted(job, text, title=""):
    """Chữ anh dán vào: thông báo tiếng Anh, đoạn lỗi, tình huống cần kịch bản."""
    first = title or next(line.strip() for line in text.splitlines() if line.strip())
    question = {
        Job.TRANSLATE: "Dịch, tóm tắt giúp anh thông báo này.",
        Job.EXPLAIN: "Giải thích giúp anh đoạn lỗi này.",
        Job.SUGGEST: "Có kịch bản nào dùng được cho tình huống này không?",
    }[job]
    if len(text) > MOST_DATA:
        raise NotAllowed(f"Dài quá {MOST_DATA:,} chữ, bỏ bớt phần không cần".replace(",", "."))
    if job == Job.SUGGEST:
        text = _catalogue() + "\n\nTình huống:\n" + text
    return _new(job, first, question, text)


def draft(platform, text):
    return _new(Job.DRAFT, text.splitlines()[0], text, platform=platform)


def summary(days):
    """Việc đã làm trong một số ngày gần đây."""
    today = timezone.localdate()
    tasks = Task.objects.kept().with_day().filter(day__gt=today - timedelta(days=days))
    ids = [str(pk) for pk in tasks.filter(day__lte=today).values_list("pk", flat=True)]
    entries = index.allowed_for_ai(Entry.objects.filter(kind=Kind.TASK, object_id__in=ids, part=0))
    entries = list(entries.order_by("at", "id"))
    if not entries:
        raise NotAllowed(f"Không có việc nào trong {days} ngày qua")
    data = "\n\n".join(f"Việc: {entry.title}\n{entry.body}" for entry in entries)
    question = f"Tóm tắt giúp anh {len(entries)} việc đã ghi trong {days} ngày qua."
    return _new(Job.SUMMARIZE, f"Việc đã làm {days} ngày qua", question, data)


def question(text, kind="", pk=""):
    """Hỏi đáp: đọc trang đang mở, các trang đã ghim, rồi các trang khớp câu hỏi nhất."""
    parts, sources, room = [], [], MOST_READ

    def add(kind, pk, title, body, limit):
        nonlocal room
        link = _link(kind, pk, title)
        page = _page(kind, title, cut(body, max(min(limit, room), len(CUT) + 1)))
        if link not in sources and len(page) <= room + 200:
            parts.append(page)
            sources.append(link)
            room -= len(page)

    if kind:
        _, title, body = source(kind, pk)
        add(kind, pk, title, body, MOST_READ)
    # Trang mẫu có sẵn chưa ai sửa thì không có tác giả, đưa cho AI chỉ làm nhiễu.
    written = Page.objects.alive().filter(is_pinned=True, author__isnull=False)
    pinned = Entry.objects.filter(
        kind=Kind.PAGE, object_id__in=[str(pk) for pk in written.values_list("pk", flat=True)]
    )
    for entry in index.allowed_for_ai(pinned).order_by(index.NEWEST):
        if room > MOST_READ - MOST_PINNED:
            add(entry.kind, entry.object_id, entry.title, entry.body, MOST_PER_PAGE)
    terms = [word for word in words.split(text, 30) if word not in NOISE and len(word) > 1]
    found = index.closest(terms[:12])[:12]
    # Trang chỉ trùng một từ chung chung thì không gửi đi.
    found = [entry for entry in found if entry.rank >= found[0].rank * CLOSE_ENOUGH]
    bodies = index.bodies(found)
    for entry in found:
        if room < 300:
            break
        add(
            entry.kind,
            entry.object_id,
            entry.title,
            _around(bodies[entry.pk], terms),
            MOST_PER_PAGE,
        )
    more = {"origin_kind": kind, "origin_id": str(pk)} if kind else {}
    return _new(
        Job.QUESTION, text.splitlines()[0], text, "\n\n".join(parts), sources=sources, **more
    )


def _around(body, terms):
    """Trang dài thì lấy đoạn quanh từ khớp đầu tiên, không lấy phần đầu trang."""
    if len(body) <= MOST_PER_PAGE:
        return body
    plain = words.fold(body)
    at = min((spot for term in terms if (spot := plain.find(term)) >= 0), default=0)
    start = max(0, at - MOST_PER_PAGE // 3)
    return ("… " if start else "") + body[start : start + MOST_PER_PAGE]


def trial(title, question, data, rules):
    """Câu của bộ chấm: lời dặn của việc thật, lưu ở loại Thử AI."""
    ask = _new(Job.TEST, title, question, data)
    ask.rules = rules
    return ask


def connection_test():
    return _new(Job.TEST, "Thử một câu", "Trả lời đúng câu này: Kết nối AI hoạt động.")
