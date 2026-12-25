"""Các thẻ trên trang Kết nối Model AI: thêm key, đổi thứ tự, chọn model, ngắt kết nối.

Giá trị key chỉ đi qua đây một lần để sang cổng AI, không lưu trong cơ sở dữ liệu. Cổng AI thử
được mới lưu. Dòng AiCard, AiKey chỉ ghi tên, thứ tự, trạng thái bật.
"""

import secrets
import string
from contextlib import contextmanager
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from audit.log import record
from audit.models import AuditEvent
from delivery import outbox
from gateway.addresses import check
from gateway.catalog import API, BRIDGE, BY_ID, LOCAL, PLAN, default_of
from gateway.net import AiError
from gateway.ollama import check_address

from . import calling, client
from .models import AiCard, AiKey, AiSettings

MAIN = "main"
LETTERS = string.ascii_lowercase + string.digits
MOST_KEYS = 10
MOST_NAMES = 20
# Nhắc trước khi mã Claude Code hết hạn.
REMIND = (timedelta(days=3), timedelta(days=14))


@contextmanager
def _locked():
    """Hai tab cùng sửa thì làm lần lượt."""
    with transaction.atomic():
        AiSettings.objects.get_or_create(pk=1)
        yield AiSettings.objects.select_for_update().get(pk=1)


def _save_order(cards):
    for at, card in enumerate(cards):
        if card.position != at:
            AiCard.objects.filter(pk=card.pk).update(position=at)


def _logged(text, card):
    record(AuditEvent.Action.UPDATE, text, obj=card)


def _put(way):
    """Lấy thẻ, chưa có thì thêm vào cuối thứ tự dùng."""
    card = AiCard.objects.filter(way=way).first()
    return card or AiCard.objects.create(way=way, position=AiCard.objects.count())


def free_slot(way):
    used = set(AiKey.objects.filter(card__way=way).values_list("slot", flat=True))
    if MAIN not in used or not BY_ID[way].is_multi:
        return MAIN
    if len(used) >= MOST_KEYS:
        raise AiError("refused", f"Mỗi thẻ chỉ lưu nhiều nhất {MOST_KEYS} key")
    return "".join(secrets.choice(LETTERS) for _ in range(8))


def _day(seconds):
    return datetime.fromtimestamp(seconds, timezone.get_current_timezone()).date()


def _add_row(card, slot, label="", is_on=True, until=None):
    expires = _day(until) if until else None
    row = AiKey.objects.filter(card=card, slot=slot).first()
    if row is None:
        at = card.keys.count()
        row = AiKey(card=card, slot=slot, position=at, is_on=is_on, label=label)
    row.expires_on = expires
    row.save()
    return row


def note_expiry(state):
    """Mã Claude Code vừa thay thì ghi lại ngày hết hạn, để nhắc lại từ đầu."""
    for key in AiKey.objects.filter(card__way="claude_code"):
        if until := _until(state, "claude_code", key.slot):
            day = _day(until)
            if day != key.expires_on:
                AiKey.objects.filter(pk=key.pk).update(expires_on=day, reminded_on=None, rests={})


def _note_models(card, listed, model):
    """Nhớ danh sách. Model mặc định mà không chạy thì lưu luôn model đã trả lời được."""
    card.listed, card.listed_at = listed, timezone.now()
    if card.used_model != model and (not card.model or model in card.names):
        card.model = "" if model == default_of(card.kind, card.model_names) else model


def _until(state, way, slot):
    return state["slots"].get(way, {}).get(slot, {}).get("until")


# Kết nối


def add_key(way, value, label="", agreed=False):
    """Thêm một API key, một mã Claude Code. Cổng AI hỏi thử được mới lưu."""
    kind = BY_ID[way]
    if kind.kind != API and way != "claude_code":
        raise AiError("refused", "Thẻ này không nhận key")
    known = AiCard.objects.filter(way=way).first()
    if kind.notice and not agreed and not (known and known.agreed_at):
        raise AiError("refused", "Đánh dấu Tôi đã hiểu trước khi lưu key")
    slot = free_slot(way)
    state = client.call("check", timeout=120, way=way, slot=slot, value=value)
    with _locked():
        card = _put(way)
        _note_models(card, state["models"], state["model"])
        if kind.notice and not card.agreed_at:
            card.agreed_at = timezone.now()
        card.save()
        _add_row(card, slot, label, until=_until(state, way, slot))
    return card


def change_key(key, value):
    """Thay giá trị, giữ nguyên tên, thứ tự."""
    card = key.card
    state = client.call("check", timeout=120, way=card.way, slot=key.slot, value=value)
    with _locked():
        key.refresh_from_db()
        key.rests = {}
        key.save()
        note_expiry(state)
        _logged(f"Đổi key {key}", card)


def connect_address(way, address, value="", names=()):
    """Ollama, hai cổng tương thích: lưu địa chỉ khi đã nối thử được."""
    kind = BY_ID[way]
    if kind.kind == LOCAL:
        address = check_address(address)
    elif kind.kind == BRIDGE:
        address = check(address)
    else:
        raise AiError("refused", "Thẻ này không có địa chỉ riêng")
    names = list(dict.fromkeys(names))[:MOST_NAMES]
    question = {"way": way, "slot": MAIN, "address": address}
    question |= {"value": value} if value else {}
    question |= {"model": names[0]} if names else {}
    state = client.call("check", timeout=120, **question)
    with _locked():
        card = _put(way)
        card.address, card.names = address, names
        if card.model and card.model not in (names or [row[0] for row in state["models"]]):
            card.model = ""
        _note_models(card, state["models"], state["model"])
        card.save()
        row = _add_row(card, MAIN)
        AiKey.objects.filter(pk=row.pk).update(rests={})
    return card


def adopt(state, named=None):
    """Thêm dòng cho key có trong cổng AI mà cơ sở dữ liệu chưa biết.

    Gói vừa đăng nhập xong thì bật luôn. API key còn lại từ bản trước thì để tắt, vì trước đây
    chưa được chọn dùng: chỉ quản trị viên mới bật cách tính tiền.
    named là [thẻ, slot, tên] vừa gõ lúc đăng nhập. Trả về các gói vừa thêm.
    """
    known = set(AiKey.objects.values_list("card__way", "slot"))
    found = {(way, slot) for way, slots in state["slots"].items() for slot in slots}
    if not found - known:
        return []
    added = []
    with _locked():
        known = set(AiKey.objects.values_list("card__way", "slot"))
        for way, slot in sorted(found - known):
            is_plan = BY_ID[way].kind == PLAN
            label = named[2] if named and named[:2] == [way, slot] else ""
            row = _add_row(_put(way), slot, label, is_plan, _until(state, way, slot))
            added += [row] if is_plan else []
    return added


# Chỉnh


def reorder(card, step):
    """step: -1 lên, 1 xuống, 0 đưa lên làm MAIN."""
    with _locked():
        cards = list(AiCard.objects.all())
        at = cards.index(card)
        to = 0 if step == 0 else min(max(at + step, 0), len(cards) - 1)
        if to == at:
            return
        cards.insert(to, cards.pop(at))
        _save_order(cards)
        _logged(f"Thứ tự dùng AI: {', '.join(card.label for card in cards)}", card)


def set_order(ways):
    """Kéo thả: danh sách mới phải có đúng các thẻ đang có."""
    with _locked():
        cards = {card.way: card for card in AiCard.objects.all()}
        if sorted(ways) != sorted(cards):
            return False
        ordered = [cards[way] for way in ways]
        _save_order(ordered)
        _logged(f"Thứ tự dùng AI: {', '.join(card.label for card in ordered)}", ordered[0])
        return True


def move_key(key, step):
    with _locked():
        keys = list(key.card.keys.all())
        at = keys.index(key)
        to = min(max(at + step, 0), len(keys) - 1)
        keys.insert(to, keys.pop(at))
        for place, row in enumerate(keys):
            AiKey.objects.filter(pk=row.pk).update(position=place)


def wake(card):
    """Dùng lại ngay, không chờ hết giờ nghỉ."""
    card.keys.update(rests={})


def _remove(card, key):
    calling.halt(way=card.way)
    if card.kind.kind != LOCAL:
        client.call("disconnect", way=card.way, slot=key.slot)


def remove_key(key):
    """Gỡ key cuối cùng thì thẻ rời khỏi thứ tự dùng."""
    card = key.card
    _remove(card, key)
    with _locked():
        key.delete()
        if not card.keys.exists():
            _drop(card)


def disconnect(card):
    for key in card.keys.all():
        _remove(card, key)
    with _locked():
        _drop(card)


def _drop(card):
    setup = AiSettings.load()
    if setup.bg_way == card.way:
        setup.bg_way, setup.bg_model, setup.bg_auto = "", "", True
        setup.save(update_fields=["bg_way", "bg_model", "bg_auto"])
    card.delete()
    _save_order(AiCard.objects.all())


# Nhắc hết hạn


def remind(today=None):
    """Báo khi mã Claude Code còn 14 ngày, còn 3 ngày."""
    today = today or timezone.localdate()
    for key in AiKey.objects.select_related("card").filter(expires_on__isnull=False, is_on=True):
        left = key.expires_on - today
        limit = next((limit for limit in REMIND if left <= limit), None)
        if limit is None or key.reminded_on and key.reminded_on >= key.expires_on - limit:
            continue
        AiKey.objects.filter(pk=key.pk).update(reminded_on=today)
        outbox.queue(
            f"{key.card.label} sắp hết hạn đăng nhập",
            f"Mã của {key} hết hạn ngày {key.expires_on:%d/%m/%Y}. "
            "Vào Trợ lý, Kết nối Model AI, bấm Lấy token mới",
        )
