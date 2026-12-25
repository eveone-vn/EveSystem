"""Trang Chép ra ngoài: mật khẩu bản cứu hộ, Synology, Google Drive, tải bản cứu hộ."""

import secrets
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import make_password
from django.core import signing
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.confirm import ConfirmForm, is_confirmed
from accounts.proof import ProofForm, prove
from accounts.roles import super_admin_only
from audit.log import record
from audit.models import AuditEvent
from vault.client import VaultProblem, vault

from .copier import key_fingerprint
from .forms import FORMS, PasswordForm
from .models import Archive, Place, Rescue

NOT_READY = "Kho mật khẩu chưa sẵn sàng, thử lại sau một phút."
# Bỏ I, O, 0, 1 vì dễ đọc nhầm khi in ra giấy. 25 ký tự là 125 bit.
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SALT = "rescue.password"
OPEN_SECONDS = 1800
TRIPS = 8
State = Place.State


def _new_password():
    parts = ("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(5))
    return "-".join(parts)


def _mark(password):
    return salted_hmac(SALT, password, algorithm="sha256").hexdigest()


def _known_kind(kind):
    if kind not in Place.Kind.values:
        raise Http404
    return Place.load(kind)


@never_cache
@require_safe
def places(request):
    rows = [Place.load(kind) for kind in Place.Kind.values]
    context = {
        "setup": Rescue.load(),
        "archives": Archive.objects.all(),
        "keep": Archive.KEEP,
        "rows": [_state(row) for row in rows],
    }
    return render(request, "rescue/places.html", context)


def _state(place):
    trips = list(place.trips.all()[:TRIPS])
    going = bool(trips and trips[0].done_at is None)
    context = {
        "place": place,
        "trips": trips,
        "is_going": going,
        # Trang tự hỏi lại trong lúc có việc đang chờ container làm.
        "is_live": place.is_on and (place.is_waiting or place.state == State.CODE or going),
        "last_error": trips[0].error if trips and not going else "",
    }
    if place.state == State.KEY and place.new_key:
        context["fingerprint"] = key_fingerprint(place.new_key)
    return context


@never_cache
@require_safe
def place_state(request, kind):
    return render(request, "rescue/state.html", {"row": _state(_known_kind(kind))})


@never_cache
@sensitive_variables()
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def password(request):
    """Trang web tạo, ghi vào kho. Ghi xong thì trang web cũng không đọc lại được."""
    form, new, token = PasswordForm(request, request.user), "", request.POST.get("ma", "")
    if request.method == "POST" and form.is_bound:
        try:
            who, mark = signing.loads(token, salt=SALT, max_age=OPEN_SECONDS)
        except (signing.BadSignature, ValueError, TypeError):
            messages.error(request, "Trang mở quá 30 phút, dùng mật khẩu mới bên dưới.")
            return redirect("cuu-ho-mat-khau")
        typed = request.POST.get("again", "").strip().upper()
        is_same = who == request.user.pk and constant_time_compare(_mark(typed), mark)
        if form.is_valid() and not is_same:
            form.add_error("again", "Chưa khớp với mật khẩu vừa hiện")
        elif is_confirmed(form, "đặt mật khẩu bản cứu hộ"):
            try:
                _save_password(request, typed)
            except VaultProblem:
                form.add_error(None, NOT_READY)
            else:
                messages.success(request, "Đã đặt mật khẩu. File đầu tiên có sau khoảng một phút.")
                return redirect("chep-ra-ngoai")
    else:
        new = _new_password()
        token = signing.dumps([request.user.pk, _mark(new)], salt=SALT)
    context = {"form": form, "new": new, "token": token, "setup": Rescue.load()}
    return render(request, "rescue/password.html", context)


@transaction.atomic
def _save_password(request, new):
    setup = Rescue.load()
    is_first = setup.password_at is None
    setup.password_at, setup.password_by = timezone.now(), request.user
    setup.password_hash, setup.error = make_password(new), ""
    setup.save()
    word = "Đặt" if is_first else "Đổi"
    record(AuditEvent.Action.UPDATE, f"{word} mật khẩu bản cứu hộ", obj=setup)
    vault().put(Rescue.PASSWORD, new)


@never_cache
@sensitive_variables()
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def place_edit(request, kind):
    """Nơi chép quyết định bản backup đi đâu nên phải xác minh lại người đang làm."""
    place = _known_kind(kind)
    if not Rescue.load().password_at:
        messages.info(request, "Đặt mật khẩu bản cứu hộ trước, sau đó mới bật chép ra ngoài.")
        return redirect("cuu-ho-mat-khau")
    form, proof = (
        FORMS[kind](request.POST or None, instance=place),
        ConfirmForm(request, request.user),
    )
    is_relink = "noi" in request.GET and place.is_on
    what = f"khai báo chép ra {place}"
    if request.method == "POST" and form.is_valid() and is_confirmed(proof, what):
        try:
            _save_place(form, is_relink)
        except VaultProblem:
            form.add_error(None, NOT_READY)
        else:
            return redirect("chep-ra-ngoai")
    context = {"form": form, "proof": proof, "place": place, "is_relink": is_relink}
    return render(request, "rescue/place.html", context)


@transaction.atomic
def _save_place(form, is_relink):
    place, secret = form.save(commit=False), form.cleaned_data["secret"]
    names = [*form.Meta.fields, "is_on"]
    place.is_on = True
    if {"host", "port"} & set(form.changed_data):
        place.key_kind = place.key_text = ""
        names += ["key_kind", "key_text"]
    place.save(update_fields=names)
    is_relink = is_relink or secret or "client_id" in form.changed_data
    more = {"linked_at": None} if is_relink else {}
    place.move(State.TRY, new_kind="", new_key="", **more)
    if secret:
        vault().put(place.secret_path, secret)


#: Hai nút đổi nơi bản backup được tin, nên đòi mã MFA hoặc Face ID, vân tay.
PROVEN = {"khoa": "xác nhận khoá máy chủ", "ngat": "ngắt chép ra"}


@never_cache
@sensitive_post_parameters()
@require_POST
def place_do(request, kind):
    """Các nút: xác nhận khoá, chép ngay, thử lại, ngắt."""
    place, action = _known_kind(kind), request.POST.get("viec")
    if not place.is_on:
        return redirect("chep-ra-ngoai")
    if action == "khoa" and (place.state != State.KEY or not place.new_key):
        return redirect("chep-ra-ngoai")
    if action == "khoa" and request.POST.get("khoa") != place.new_key:
        # So lại với khoá người dùng vừa nhìn thấy, tránh xác nhận nhầm khoá đến sau.
        messages.error(request, "Khoá vừa đổi, so lại dấu vân tay mới.")
        return redirect("chep-ra-ngoai")
    if action in PROVEN:
        form = ProofForm(request, request.user, is_sent="xac-minh" in request.POST)
        if not (form.is_valid() and prove(form, f"{PROVEN[action]} {place}")):
            context = {"place": place, "form": form, "action": action}
            if action == "khoa":
                context["fingerprint"] = key_fingerprint(place.new_key)
            return render(request, "rescue/prove.html", context)
    if action == "ngat":
        return _turn_off(request, place)
    if action == "khoa":
        place.key_kind, place.key_text = place.new_kind, place.new_key
        place.save(update_fields=["key_kind", "key_text"])
        place.move(State.TRY, new_kind="", new_key="")
    elif action == "chep" and place.state == State.GOOD:
        place.put(asked_at=timezone.now())
        messages.success(request, f"Đang chép ra {place}")
    elif action == "thu" and place.state == State.BAD and place.can_retry:
        place.move(State.TRY)
    return redirect("chep-ra-ngoai")


def _turn_off(request, place):
    try:
        with transaction.atomic():
            place.is_on = False
            place.key_kind = place.key_text = ""
            place.save(update_fields=["is_on", "key_kind", "key_text"])
            vault().drop(place.secret_path)
    except VaultProblem:
        messages.error(request, NOT_READY)
    else:
        messages.success(request, f"Đã ngắt {place}. Các bản đã chép ra vẫn còn nguyên ở đó.")
    return redirect("chep-ra-ngoai")


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
@super_admin_only
def download(request, pk):
    """Chạy trong container cong, nơi gắn thư mục bản cứu hộ. File đã khoá bằng mật khẩu cứu hộ."""
    archive = get_object_or_404(Archive, pk=pk)
    form = ConfirmForm(request, request.user)
    if request.method != "POST" or not is_confirmed(form, f"tải bản cứu hộ {archive.name}"):
        return render(request, "rescue/download.html", {"archive": archive, "form": form})
    try:
        file = (Path(settings.RESCUE_ROOT) / archive.name).open("rb")
    except OSError:
        messages.error(request, "File này không còn trên đĩa, chờ lần đóng kế tiếp.")
        return redirect("chep-ra-ngoai")
    record(AuditEvent.Action.EXPORT, f"Tải bản cứu hộ {archive.name}")
    return FileResponse(file, as_attachment=True, filename=archive.name)
