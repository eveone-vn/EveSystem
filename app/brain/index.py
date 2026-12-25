"""Giữ chỉ mục tìm kiếm khớp với dữ liệu gốc."""

import logging
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.signals import post_delete, post_save
from django.urls import reverse

from access import scope
from inventory.models import Device

from . import words
from .models import Entry, Kind, NotForAi, closed_to_ai
from .sources import BY_KIND, GROUPS, SOURCES

log = logging.getLogger("eve.brain")

BATCH = 200
# Đủ nhiều để lật trang, đủ ít để một câu tìm chung chung không đọc cả chỉ mục.
MOST = 500
# Danh sách kết quả có thể tới vài trăm dòng, nội dung chỉ đọc cho dòng đang hiện.
HEAVY = ("body", "key", "title_key", "vector")
NEWEST = F("at").desc(nulls_last=True)


def _write(kind, rows):
    """Ghi các mục của một loạt dòng gốc, bỏ những phần không còn."""
    source = BY_KIND[kind]
    entries, count = [], {}
    for row in rows:
        drafts = list(source.build(row))
        count[str(row.pk)] = len(drafts)
        for part, draft in enumerate(drafts):
            title = draft.title.replace("\0", "")[:200]
            body = draft.body.replace("\0", "")
            entries.append(
                Entry(
                    kind=kind,
                    object_id=str(row.pk),
                    part=part,
                    label=draft.label[:80],
                    title=title,
                    body=body,
                    title_key=words.key(title),
                    key=words.key(body),
                    device_id=draft.device_id,
                    site_id=draft.site_id,
                    at=draft.at,
                    owner_id=draft.owner_id,
                )
            )
    Entry.every.bulk_create(
        entries,
        batch_size=BATCH,
        update_conflicts=True,
        unique_fields=["kind", "object_id", "part"],
        update_fields=[
            "label", "title", "body", "title_key", "key", "device_id", "site_id", "at", "owner_id",
        ],
    )  # fmt: skip
    left = Q()
    for object_id, parts in count.items():
        left |= Q(object_id=object_id, part__gte=parts)
    if left:
        Entry.every.filter(left, kind=kind).delete()


def _batches(rows):
    batch = []
    for row in rows.iterator(chunk_size=BATCH):
        batch.append(row)
        if len(batch) == BATCH:
            yield batch
            batch = []
    if batch:
        yield batch


def refresh(kind, **where):
    for batch in _batches(BY_KIND[kind].rows().filter(**where)):
        _write(kind, batch)


def drop(kind, pk):
    Entry.every.filter(kind=kind, object_id=str(pk)).delete()
    NotForAi.objects.filter(kind=kind, object_id=str(pk)).delete()


def _renamed(kind, pk, name):
    """Đổi tên thiết bị, địa điểm thì những mục có nhắc tên đó phải dựng lại."""
    return Entry.every.filter(kind=kind, object_id=str(pk), part=0).exclude(title=name).exists()


def _changed(kind, pk):
    source = BY_KIND[kind]
    row = source.rows().filter(pk=pk).first()
    if row is None:
        # Vào thùng rác thì ra khỏi chỉ mục, dấu "không gửi AI" vẫn giữ để lấy lại còn đúng.
        Entry.every.filter(kind=kind, object_id=str(pk)).delete()
        return
    follow = kind in (Kind.DEVICE, Kind.SITE) and _renamed(kind, pk, row.name)
    _write(kind, [row])
    if follow:
        column = "device_id" if kind == Kind.DEVICE else "site_id"
        for other in (Kind.TASK, Kind.PLAN, Kind.EXPIRY, Kind.INCIDENT):
            refresh(other, **{column: pk})
        if kind == Kind.DEVICE:
            refresh(Kind.FINDING, device_id=pk)
            refresh(Kind.BACKUP, source__device_id=pk)
            refresh(Kind.CONFIG, device_id=pk)
        else:
            refresh(Kind.DEVICE, site_id=pk)
            refresh(Kind.SUBNET, site_id=pk)


def _safely(change, *args):
    """Chỉ mục lỗi thì việc lưu dữ liệu vẫn phải xong. Lần đối chiếu hằng ngày sẽ bù lại."""
    try:
        # Người vừa lưu có thể không được xem hết các trang có nhắc tới thứ này.
        with scope.everything(), transaction.atomic():
            change(*args)
    except Exception:
        log.exception("Chưa cập nhật được Second Brain cho %s %s", *args)


_later = ContextVar("later", default=None)


@contextmanager
def together():
    """Nhập cả file Excel: gom các trang bị ảnh hưởng, dựng mỗi trang một lần ở cuối."""
    waiting = {}
    token = _later.set(waiting)
    try:
        yield
    finally:
        _later.reset(token)
    fresh = defaultdict(list)
    for (kind, pk), is_new in waiting.items():
        if is_new:
            fresh[kind].append(pk)
        else:
            _safely(_changed, kind, pk)
    for kind, pks in fresh.items():
        _safely(_added, kind, pks)


def _added(kind, pks):
    refresh(kind, pk__in=pks)


def _soon(kind, pk, is_new=False):
    """Dựng lại một trang: ngay bây giờ, hoặc ở cuối nếu đang nhập cả loạt."""
    waiting = _later.get()
    if waiting is None:
        _safely(_changed, kind, pk)
    else:
        waiting.setdefault((kind, pk), is_new)


def watch():
    """Nối tín hiệu lưu, xoá của mọi bảng nguồn."""
    for source in SOURCES:
        kind = source.kind

        def saved(instance, raw=False, created=False, kind=kind, **_):
            if not raw:
                _soon(kind, instance.pk, is_new=created)

        def deleted(instance, kind=kind, **_):
            _safely(drop, kind, instance.pk)

        key = f"brain:{kind}"
        post_save.connect(saved, sender=source.model, weak=False, dispatch_uid=key)
        post_delete.connect(deleted, sender=source.model, weak=False, dispatch_uid=key)
        for model, owners in source.children:

            def child_changed(instance, raw=False, created=False, kind=kind, owners=owners, **_):
                # Thiết bị vừa thêm thì chưa trang nào nhắc tới.
                if not raw and not (created and isinstance(instance, Device)):
                    for pk in owners(instance):
                        _soon(kind, pk)

            for signal in (post_save, post_delete):
                signal.connect(
                    child_changed, sender=model, weak=False, dispatch_uid=f"{key}:{model.__name__}"
                )


def sync():
    """Đối chiếu toàn bộ: thêm mục còn thiếu, xoá mục không còn gốc."""
    for source in SOURCES:
        for batch in _batches(source.rows().order_by("pk")):
            with transaction.atomic():
                _write(source.kind, batch)
        alive = {str(pk) for pk in source.rows().values_list("pk", flat=True)}
        known = Entry.every.filter(kind=source.kind).values_list("object_id", flat=True)
        gone = set(known.distinct()) - alive
        for object_id in gone:
            drop(source.kind, object_id)


def bodies(entries):
    return dict(Entry.every.filter(pk__in=[e.pk for e in entries]).values_list("pk", "body"))


def url_of(entry):
    return reverse(BY_KIND[entry.kind].url, args=[entry.object_id])


def _quoted(word):
    word = word.replace("\\", " ").replace("'", " ").strip()
    return f"'{word}':*" if word else ""


def allowed_for_ai(entries):
    """Bỏ các trang anh đánh dấu không gửi cho AI."""
    for kind in Kind:
        entries = entries.exclude(kind=kind, object_id__in=closed_to_ai(kind).values("object_id"))
    return entries


def closest(terms, kinds=None, for_ai=True, among=None):
    """Mục có bất kỳ từ nào trong câu hỏi, khớp nhiều đứng trước. among: chỉ tìm trong số này."""
    raw = " | ".join(filter(None, map(_quoted, terms)))
    if not raw:
        return []
    query = SearchQuery(raw, search_type="raw", config="simple")
    found = (Entry.objects.all() if among is None else among).filter(vector=query)
    if for_ai:
        found = allowed_for_ai(found)
    if kinds:
        found = found.filter(kind__in=kinds)
    return _best(
        found.annotate(rank=SearchRank(F("vector"), query)).order_by("-rank", NEWEST, "id")
    )


def open_to(user):
    """Mục người này được thấy. Không nói là ai thì chỉ có mục chung."""
    return Entry.every.seen_by(user) if user else Entry.objects.all()


def search(text, kinds=None, for_ai=False, user=None):
    """Các mục khớp mọi từ, mỗi trang gốc chỉ lấy phần khớp nhất. Trả về (mục, từ đã tìm)."""
    found = open_to(user)
    if kinds:
        found = found.filter(kind__in=kinds)
    if for_ai:
        found = allowed_for_ai(found)
    terms = words.split(text)
    if not terms:
        return list(found.filter(part=0).defer(*HEAVY).order_by(NEWEST, "title")[:MOST]), []
    # Một tài liệu dài khớp cả trăm phần không được lấn chỗ của trang khác.
    raw = " & ".join(filter(None, map(_quoted, terms)))
    ranked = found.none()
    if raw:
        query = SearchQuery(raw, search_type="raw", config="simple")
        ranked = found.filter(vector=query).annotate(rank=SearchRank(F("vector"), query))
    rows = _best(ranked.order_by("-rank", NEWEST, "id")) if raw else []
    if not rows:
        # Tìm một đoạn nằm giữa từ, ví dụ "cn1" trong "RT-CN1" viết liền.
        for term in terms:
            found = found.filter(Q(key__contains=term) | Q(title_key__contains=term))
        rows = _best(found.order_by(NEWEST, "id"))
    return rows, terms


def _best(rows):
    seen, kept = set(), []
    for entry in rows.defer(*HEAVY)[: 4 * MOST]:
        if (entry.kind, entry.object_id) not in seen:
            seen.add((entry.kind, entry.object_id))
            kept.append(entry)
            if len(kept) == MOST:
                break
    return kept


def counts(user=None):
    """Số trang của từng nhóm, cho cột "Loại trang"."""
    totals = dict(
        open_to(user).filter(part=0).values_list("kind").annotate(n=Count("id")).order_by()
    )
    return [(slug, name, sum(totals.get(k, 0) for k in kinds)) for slug, name, kinds in GROUPS]


def remove_expired():
    """Xoá hẳn trang, tài liệu đã nằm trong thùng rác quá 30 ngày."""
    from .documents import remove
    from .models import Document, Page

    for page in Page.every.expired():
        page.delete()
    for document in Document.objects.expired():
        remove(document)
