"""Trang Kết nối Model AI. Bố cục, chữ, cách dùng làm theo trang Models của EveBrain (MIT).

Mọi nút gửi về một địa chỉ theo tên việc. Xong thì quay lại trang, htmx chỉ thay phần #ket-noi
nên trang không giật. Sai thì hiện lại đúng ô vừa nhập, riêng key không bao giờ gửi trả lại.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from gateway.catalog import API, BRIDGE, BY_ID, LOCAL, PLAN, TILES
from gateway.net import AiError

from . import calling, cards, client, gather, picks, prices
from .models import EFFORTS, AiCard, AiKey, AiSettings, State

HOME = "hoi-ai-ket-noi"
OWN = "rieng"
# Danh sách model nhớ năm phút như EveBrain, bấm Tải lại danh sách thì đọc lại ngay.
LIST_LIFE = timedelta(minutes=5)
SOON = 7
LABEL = "ai-ten-moi"
RESTING = {
    "limit": "Hết lượt, mở lại {}",
    "auth": "Lỗi khoá, thử lại {}",
    "down": "Không kết nối được, thử lại {}",
    "model": "Model không có, thử lại {}",
}


@dataclass
class Trouble:
    """Việc vừa hỏng: mở lại đúng khung đó kèm câu báo lỗi, chữ đã gõ."""

    act: str = ""
    way: str = ""
    key: str = ""
    text: str = ""
    typed: dict = field(default_factory=dict)

    @property
    def is_inline(self):
        """Câu báo lỗi nằm ngay trong khung vừa nhập."""
        return self.act in ("them-key", "doi-key", "dia-chi", "dang-nhap", "dan-ma")


def _clock(seconds):
    at = datetime.fromtimestamp(seconds, timezone.get_current_timezone())
    return f"{at:%H:%M}" if at.date() == timezone.localdate() else f"{at:%H:%M %d/%m}"


def role(at):
    return f"Dự phòng {at}" if at else "MAIN"


def _expiry(key):
    if not key.expires_on:
        return None
    left, day = (key.expires_on - timezone.localdate()).days, f"{key.expires_on:%d/%m/%Y}"
    if left < 0:
        return {"text": f"đã hết hạn {day}", "level": "expired"}
    if left <= SOON:
        return {"text": f"sắp hết hạn {day}, còn {left} ngày", "level": "soon"}
    return {"text": f"hết hạn {day}, còn {left} ngày", "level": "ok"}


def _key_state(key, about, model):
    until, why = key.rest_of(model)
    if not key.is_on:
        return "off", "đang tắt"
    if about is None and not key.card.kind.key_optional:
        return "nokey", "chưa có key"
    if about and about.get("state") == "refused":
        return "nokey", "phải đăng nhập lại"
    if limited := (about or {}).get("limited_until"):
        return "resting", RESTING["limit"].format(_clock(limited))
    if until:
        return "resting", RESTING.get(why, RESTING["limit"]).format(_clock(until))
    return "ready", "sẵn sàng"


def _key_rows(card, slots):
    rows, is_used = [], False
    for key in card.keys.all():
        about = slots.get(key.slot)
        state, text = _key_state(key, about, card.used_model)
        if state == "ready" and not is_used:
            state, text, is_used = "using", "đang dùng", True
        about = about or {}
        last4, email = about.get("last4", ""), about.get("email", "")
        kind = "Token" if card.kind.kind == PLAN else "Key"
        used = about.get("used")
        rows.append(
            {
                "key": key,
                "state": state,
                "text": text,
                "name": key.label or email or (f"{kind} ••••{last4}" if last4 else kind),
                "last4": last4 if key.label else "",
                "email": email if key.label else "",
                "plan": about.get("plan", ""),
                "used": round(used) if used is not None else None,
                "expiry": _expiry(key),
                "has_key": bool(about),
            }
        )
    return rows


def _card_view(card, at, slots, setup):
    keys = _key_rows(card, slots)
    price_in, price_out, source = prices.of(card, card.used_model)
    return {
        "card": card,
        "kind": card.kind,
        "role": role(at),
        "is_main": at == 0,
        "keys": keys,
        "rests": any(row["state"] == "resting" for row in keys),
        "shows_keys": card.kind.kind in (API, PLAN) or any(row["has_key"] for row in keys),
        "is_background": not setup.bg_auto and setup.bg_way == card.way,
        "price": {"in": price_in, "out": price_out, "source": source},
    }


def _signing(state):
    """Lần đăng nhập đang chờ, kèm số phút còn lại."""
    if run := state["signing"]:
        run["minutes"] = (run.get("left", 0) + 59) // 60
    return run or {}


def _open_adding(views, signing, trouble):
    """Thẻ đang thêm tài khoản, thêm key dở thì mở sẵn khung đó."""
    for view in views:
        slots = [row["key"].slot for row in view["keys"]]
        is_signing = signing.get("way") == view["kind"].id and signing["slot"] not in slots
        failed = trouble.way == view["kind"].id and not trouble.key
        view["adds"] = is_signing or failed and trouble.act in ("them-key", "dang-nhap")


def gateway_state():
    """(trạng thái, lỗi). Cổng AI không trả lời thì trang vẫn mở được để xem, để tắt AI."""
    try:
        return client.call("state", timeout=8), ""
    except AiError as problem:
        return {"slots": {}, "signing": None, "claude_box": False}, problem.text


def _show(request, trouble=None):
    state, down = gateway_state()
    if not down:
        for key in cards.adopt(state, request.session.get(LABEL)):
            request.session.pop(LABEL, None)
            messages.success(request, f"Đã kết nối {key.card.label}")
    setup, slots = AiSettings.load(), state["slots"]
    ordered = list(AiCard.objects.prefetch_related("keys"))
    views = [
        _card_view(card, at, slots.get(card.way, {}), setup) for at, card in enumerate(ordered)
    ]
    mine = {card.way for card in ordered}
    trouble, signing = trouble or Trouble(), _signing(state)
    _open_adding(views, signing, trouble)
    opened = signing.get("way") or (trouble.way if trouble.is_inline else "")
    ollama = next((view for view in views if view["card"].way == LOCAL_WAY), None)
    spent = setup.spent()
    context = {
        "tab": OWN if request.GET.get("tab") == OWN else "",
        "setup": setup,
        "said": list(messages.get_messages(request)),
        "down": down,
        "cards": views,
        "tiles": [BY_ID[way] for way in TILES if way not in mine],
        "count": sum(way not in mine for way in TILES),
        "ollama": ollama,
        "bg_card": next((card for card in ordered if card.way == setup.bg_way), None),
        "picks": setup.picks.get(ordered[0].way) if ordered else None,
        "efforts": EFFORTS,
        "signing": signing,
        "opened": opened if opened not in mine else "",
        "local_kind": BY_ID[LOCAL_WAY],
        "claude_box": state["claude_box"],
        "trouble": trouble,
        "spent": spent,
        "percent": min(100, round(spent * 100 / setup.monthly_usd)),
        "is_near": setup.is_near_limit(spent),
        "checked_on": prices.CHECKED_ON,
        "can_try": setup.is_on and any(row["state"] == "using" for v in views for row in v["keys"]),
    }
    return render(request, "assistant/connect/page.html", context)


LOCAL_WAY = "ollama"


@never_cache
@require_safe
def page(request):
    return _show(request)


# Danh sách model trong ô chọn


@never_cache
@require_safe
def models(request, way):
    """Các dòng của ô chọn model. ?lai=1 là đọc lại từ hãng."""
    card, setup = get_object_or_404(AiCard, way=way), AiSettings.load()
    problem, is_live = "", bool(card.listed_at)
    is_old = not card.listed_at or card.listed_at < timezone.now() - LIST_LIFE
    if not card.names and (is_old or request.GET.get("lai")):
        key = card.keys.filter(is_on=True).first() or card.keys.first()
        try:
            calling.list_models(card, key)
            is_live = True
        except AiError as error:
            problem, is_live = calling.said(error), False
    is_background = request.GET.get("nen") == "1"
    context = {
        "card": card,
        "act": "model-nen" if is_background else "model",
        "chosen": setup.bg_model if is_background else card.model,
        "names": [name for name in card.model_names if name != card.default_model],
        "problem": problem,
        "is_live": is_live,
        "is_background": is_background,
    }
    return render(request, "assistant/connect/models.html", context)


@never_cache
@require_safe
def waiting(request):
    """Trang đang chờ đăng nhập gọi mỗi năm giây. Có kết quả thì tải lại cả trang."""
    state, down = gateway_state()
    run = state["signing"]
    answer = HttpResponse(status=204)
    if not down and not (run and run["state"] == "waiting"):
        answer = HttpResponse()
        answer["HX-Refresh"] = "true"
    return answer


# Các việc


def _card(request):
    return get_object_or_404(AiCard, way=request.POST.get("the"))


def _key(request):
    pk = request.POST.get("khoa", "")
    if not pk.isdecimal():
        raise Http404
    return get_object_or_404(AiKey.objects.select_related("card"), pk=pk)


def _kind(request):
    way = request.POST.get("the")
    if way not in BY_ID:
        raise Http404
    return BY_ID[way]


def _text(request, name, most):
    return " ".join(request.POST.get(name, "").replace("\0", "").split())[:most]


def _secret(request, name="gia-tri"):
    """Chép từ trang của hãng hay lẫn dấu cách, xuống dòng."""
    value = "".join(request.POST.get(name, "").split())
    if not value:
        raise AiError("empty", "Nhập key trước")
    if len(value) > 400 or not value.isascii():
        raise AiError("refused", "Key có ký tự lạ hoặc quá dài, chép lại")
    return value


def _add_key(request):
    kind = _kind(request)
    label = _text(request, "ten", 40)
    cards.add_key(kind.id, _secret(request), label, agreed="hieu" in request.POST)
    return "Đã kiểm tra và lưu"


def _change_key(request):
    cards.change_key(_key(request), _secret(request))
    return "Đã kiểm tra và lưu"


def _connect_address(request):
    kind = _kind(request)
    if kind.kind not in (LOCAL, BRIDGE):
        raise Http404
    known = AiCard.objects.filter(way=kind.id).first()
    address = _text(request, "dia-chi", 300)
    if not address:
        raise AiError("empty", "Nhập địa chỉ trước")
    value = "".join(request.POST.get("gia-tri", "").split())
    if kind.id == LOCAL_WAY:
        address = _ollama_address(address)
    elif known and not value and address.rstrip("/") != known.address:
        # Key cũ không được tự gửi sang máy chủ khác.
        state, _ = gateway_state()
        if state["slots"].get(kind.id):
            raise AiError("refused", "Địa chỉ đổi thì nhập lại key")
    if not known and not value and not kind.key_optional:
        raise AiError("empty", "Nhập key trước")
    names = [name.strip() for name in request.POST.get("model", "").split(",")]
    names = [name for name in names if name] if kind.kind == BRIDGE else []
    cards.connect_address(kind.id, address, value, names)
    return "Đã kiểm tra và lưu"


def _ollama_address(address):
    address = (address if "://" in address else f"http://{address}").rstrip("/")
    if any(name in address for name in ("//localhost", "//127.", "//0.0.0.0")):
        raise AiError(
            "refused",
            "EveSystem chạy trong container nên không dùng được localhost. "
            "Nhập IP của máy chạy Ollama trong mạng nội bộ",
        )
    return address if address.rpartition(":")[2].isdecimal() else f"{address}:11434"


def _check_again(request):
    card = _card(request)
    key = card.keys.filter(is_on=True).first()
    if key is None:
        raise AiError("refused", "Thẻ này chưa có key nào đang bật")
    where = {"address": card.address} if card.address else {}
    where |= {"model": card.model} if card.model else {}
    state = client.call("check", timeout=120, way=card.way, slot=key.slot, **where)
    cards.wake(card)
    card.listed, card.listed_at = state["models"], timezone.now()
    card.save(update_fields=["listed", "listed_at"])
    return f"Kết nối tốt, đọc được {len(state['models'])} model"


def _set_model(request):
    card, name = _card(request), request.POST.get("model", "")
    if name and name not in card.model_names:
        raise AiError("refused", "Model này không có trong danh sách của hãng")
    card.model = name
    card.save(update_fields=["model"])
    return "Đã lưu"


def _level(request):
    level = request.POST.get("muc", "")
    if level and level not in dict(EFFORTS):
        raise Http404
    return level


def _set_effort(request):
    card = _card(request)
    card.effort = _level(request)
    card.save(update_fields=["effort"])
    return "Đã lưu"


def _set_price(request):
    card, typed = _card(request), []
    for name in ("vao", "ra"):
        try:
            value = float(request.POST.get(name, "").replace(",", "."))
        except ValueError:
            raise AiError("refused", "Nhập giá bằng số, ví dụ 0,5") from None
        if not 0 <= value <= 1000:
            raise AiError("refused", "Giá từ 0 tới 1.000 USD cho một triệu token")
        typed.append(round(value, 4))
    card.price_in, card.price_out = typed
    card.save(update_fields=["price_in", "price_out"])
    return "Đã lưu giá"


def _move(request):
    card = _card(request)
    cards.reorder(card, {"len": -1, "xuong": 1}.get(request.POST.get("huong"), 0))
    at = list(AiCard.objects.values_list("pk", flat=True)).index(card.pk)
    return f"{card.label} giờ là {role(at)}"


def _order(request):
    ways = request.POST.get("thu-tu", "").split(",")
    if not cards.set_order(ways):
        raise AiError("refused", "Danh sách vừa đổi ở tab khác. Tải lại trang rồi kéo lại")
    return f"{BY_ID[ways[0]].label} là MAIN"


def _wake(request):
    card = _card(request)
    cards.wake(card)
    return f"{card.label} dùng lại được ngay"


def _disconnect(request):
    card = _card(request)
    cards.disconnect(card)
    return f"Đã ngắt kết nối {card.label}"


def _toggle_key(request):
    key = _key(request)
    key.is_on = not key.is_on
    key.save(update_fields=["is_on"])
    if not key.is_on:
        calling.halt(way=key.card.way)
    return "Đã lưu"


def _rename_key(request):
    key = _key(request)
    key.label = _text(request, "ten", 40)
    key.save(update_fields=["label"])
    return "Đã lưu"


def _move_key(request):
    cards.move_key(_key(request), -1 if request.POST.get("huong") == "len" else 1)
    return "Đã lưu"


def _remove_key(request):
    key = _key(request)
    cards.remove_key(key)
    return f"Đã gỡ {key}"


def _background(request):
    """Tự động, chọn cố định một thẻ, hoặc đổi mức suy nghĩ."""
    setup = AiSettings.load()
    before = setup.bg_way
    if "muc" in request.POST:
        setup.bg_effort = _level(request)
    if "che-do" in request.POST:
        setup.bg_auto = request.POST["che-do"] == "tu-dong"
        if not setup.bg_auto:
            chosen = AiCard.objects.filter(way=request.POST.get("the")).first()
            card = chosen or AiCard.objects.first()
            if card is None:
                raise AiError("refused", "Kết nối ít nhất một Model trước")
            setup.bg_way = card.way
            setup.bg_model = setup.bg_model if card.way == before else ""
    setup.save()
    return "Đã lưu"


def _background_model(request):
    setup, card = AiSettings.load(), _card(request)
    name = request.POST.get("model", "")
    if name and name not in card.model_names:
        raise AiError("refused", "Model này không có trong danh sách của hãng")
    setup.bg_auto, setup.bg_way, setup.bg_model = False, card.way, name
    setup.save()
    return "Đã lưu"


def _pick_again(request):
    picks.forget()
    return "MAIN sẽ chọn lại trong ít phút nữa"


def _sign_in(request):
    kind = _kind(request)
    if kind.kind != PLAN:
        raise Http404
    how = "browser" if request.POST.get("cach") == "browser" else "code"
    if request.POST.get("khoa"):
        key = _key(request)
        slot = key.slot
        AiKey.objects.filter(pk=key.pk).update(rests={})
    else:
        slot = cards.free_slot(kind.id)
        request.session[LABEL] = [kind.id, slot, _text(request, "ten", 40)]
    client.call("connect", way=kind.id, slot=slot, how=how)
    record(AuditEvent.Action.UPDATE, f"Xin đăng nhập {kind.label} cho trợ lý AI")
    return ""


def _finish_sign_in(request):
    text = request.POST.get("ma", "").strip()
    if not text:
        raise AiError("empty", "Dán mã trước")
    state = client.call("finish", timeout=90, text=text[:4096])
    cards.note_expiry(state)
    return ""


def _cancel_sign_in(request):
    client.call("cancel")
    request.session.pop(LABEL, None)
    return "Đã huỷ, mã vừa rồi không dùng được nữa"


def _limit(request):
    value = request.POST.get("tran", "")
    if not value.isdecimal() or not 1 <= int(value) <= 500:
        raise AiError("refused", "Trần từ 1 tới 500 USD")
    setup = AiSettings.load()
    setup.monthly_usd = int(value)
    setup.save()
    return "Đã lưu trần tiền"


def _switch(request):
    """Tắt thì dừng luôn câu đang hỏi."""
    setup = AiSettings.load()
    setup.is_on = request.POST.get("bat") == "1"
    setup.save()
    if not setup.is_on:
        calling.halt()
    return "Đã bật AI" if setup.is_on else "Đã tắt AI, không gửi gì đi nữa"


ACTS = {
    "them-key": _add_key,
    "doi-key": _change_key,
    "dia-chi": _connect_address,
    "kiem-tra": _check_again,
    "model": _set_model,
    "muc": _set_effort,
    "gia": _set_price,
    "doi-cho": _move,
    "thu-tu": _order,
    "dung-lai": _wake,
    "ngat": _disconnect,
    "bat-key": _toggle_key,
    "ten-key": _rename_key,
    "doi-cho-key": _move_key,
    "go-key": _remove_key,
    "nen": _background,
    "model-nen": _background_model,
    "chon-lai": _pick_again,
    "dang-nhap": _sign_in,
    "dan-ma": _finish_sign_in,
    "huy": _cancel_sign_in,
    "tran": _limit,
    "bat-tat": _switch,
}
KEPT = ("ten", "dia-chi", "model", "cach")


@require_POST
def act(request, name):
    if name not in ACTS:
        raise Http404
    try:
        said = ACTS[name](request)
    except AiError as problem:
        way, key = request.POST.get("the", ""), request.POST.get("khoa", "")
        typed = {field.replace("-", "_"): _text(request, field, 600) for field in KEPT}
        return _show(request, Trouble(name, way, key, calling.said(problem), typed))
    if said:
        messages.success(request, said)
    query = {"tab": OWN} if request.GET.get("tab") == OWN else None
    return redirect(reverse(HOME, query=query))


@require_POST
def try_out(request):
    """Thử một câu cố định, không có dữ liệu nào nên không cần bước xem bản đã che."""
    if not AiSettings.load().is_on:
        messages.warning(request, "AI đang tắt, bật lại rồi thử")
        return redirect(HOME)
    ask = gather.connection_test()
    ask.state, ask.sent_at, ask.user = State.WAITING, timezone.now(), request.user
    ask.save()
    return redirect(ask)
