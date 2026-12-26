"""Nhân sự: tài khoản, vai trò, chi nhánh, chờ duyệt. Trừ Chờ duyệt thì chỉ Super Admin mở được."""

import time

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_not_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import resolve, reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts import mfa
from accounts.lock import LOCKED, fail, is_locked
from accounts.models import Passkey
from accounts.views import PENDING
from audit.log import record
from audit.models import AuditEvent
from core import menu
from core.params import id_param, text_param
from delivery.models import DeliverySettings
from inventory.models import Site
from runs import grants
from runs.models import Grant

from . import grid, invites
from .catalog import DELETE, FREE, PARTS, RISKS, ROLES, TASKS
from .forms import NewPasswordForm, PersonForm, ReasonForm, RoleForm, TemporaryForm
from .guard import read_ticket
from .models import Ask, Member, Own, Role
from .rights import Rights
from .signals import approved, asked, joined

TABS = (
    ("nhan-su", "Nhân viên"),
    ("vai-tro", "Vai trò, quyền"),
    ("chi-nhanh", "Chi nhánh"),
    ("cho-duyet", "Chờ duyệt"),
)
FILTERS = (
    ("", "Tất cả"),
    ("cho", "Chờ kích hoạt"),
    ("rieng", "Có quyền chỉnh riêng"),
    ("khoa", "Đã khoá, hết hạn"),
)
SHOWN_ASKS = 30
# Việc làm bằng một nút: sau khi được duyệt thì mở trang có nút đó. Trang có form thì mở lại được.
PAGES = {
    "ip-xuat": "ip",
    "so-do-pdf": "so-do",
    "giam-sat-trang-thai": "thiet-bi-chi-tiet",
    "su-co-binh-thuong": "su-co-xem",
    "kenh-gui-dung": "kenh-gui",
}
ACTIVATING = "kich_hoat"


def waiting_for(user):
    """Các yêu cầu đang chờ mà người này được duyệt. Không ai duyệt yêu cầu của chính mình."""
    rights = Rights(user)
    rows = Ask.objects.waiting().exclude(user=user).select_related("user", "site")
    return [row for row in rows if rights.risk(row.risk, row.site_id or 0) == FREE]


def _page(request, page, template, **context):
    can_all = request.access.rights.is_super
    context["tabs"] = [
        {"url": reverse(name), "label": label, "current": name == page, "name": name}
        for name, label in TABS
        if can_all or name == "cho-duyet"
    ]
    context["waiting"] = len(waiting_for(request.user))
    return render(request, template, context)


# Nhân viên


def _people():
    return Member.objects.select_related("user", "role").prefetch_related("sites")


@never_cache
@require_safe
def people(request):
    today = timezone.localdate()
    live = Q(own__until=None) | Q(own__until__gte=today)
    rows = _people().annotate(own_count=Count("own", filter=live, distinct=True))
    rows = list(rows.order_by("user__first_name", "user__username"))
    picks = {
        "": lambda row: True,
        "cho": lambda row: row.state == "waiting",
        "rieng": lambda row: row.own_count > 0,
        "khoa": lambda row: row.state == "off",
    }
    text, chosen = text_param(request, "tim").lower(), request.GET.get("loc", "")
    role = id_param(request, "vai-tro")

    def fits(row):
        words = f"{row.user.shown_name} {row.user.username} {row.job} {row.user.email}".lower()
        places = " ".join(f"{site.code} {site.name}" for site in row.sites.all()).lower()
        return text in f"{words} {places}" and role in (None, row.role_id)

    pick = picks.get(chosen, picks[""])
    return _page(
        request,
        "nhan-su",
        "access/people.html",
        rows=[row for row in rows if pick(row) and fits(row)],
        filters=[
            {"key": key, "label": label, "count": sum(map(picks[key], rows))}
            for key, label in FILTERS
        ],
        chosen=chosen if chosen in picks else "",
        text=text,
        roles=Role.objects.all(),
        role=role,
        owners=get_user_model().objects.filter(is_superuser=True, is_active=True),
    )


@never_cache
@require_http_methods(["GET", "POST"])
def person_new(request):
    form = PersonForm(request.POST or None)
    can_mail = DeliverySettings.load().can_mail
    if request.method == "POST" and form.is_valid():
        if not can_mail:
            form.add_error(None, "Khai hộp thư Gmail ở Kênh gửi trước, để gửi được thư kích hoạt")
        else:
            data = form.cleaned_data
            with transaction.atomic():
                user = get_user_model()(
                    username=data["username"], first_name=data["name"], email=data["email"]
                )
                user.is_active = False
                user.set_unusable_password()
                user.save()
                form.instance.user = user
                member = form.save()
                invites.send(user, request.user)
            messages.success(request, f"Đã tạo tài khoản, đang gửi thư tới {user.email}")
            return redirect("nhan-su-xem", member.pk)
    return _page(
        request, "nhan-su", "access/person_new.html", form=form, can_mail=can_mail, **_boxes(form)
    )


def _boxes(form):
    """Các ô chọn vai trò, chi nhánh, kèm mô tả mà form không có."""
    role, sites = str(form["role"].value()), form["sites"].value() or []
    chosen = {str(getattr(site, "pk", site)) for site in sites}
    return {
        "role_boxes": [{"item": row, "on": str(row.pk) == role} for row in Role.objects.all()],
        "site_boxes": [{"item": row, "on": str(row.pk) in chosen} for row in _sites()],
    }


def _sites():
    return Site.objects.annotate(size=Count("devices", filter=Q(devices__is_active=True)))


def _member(pk):
    return get_object_or_404(_people(), pk=pk)


@never_cache
@require_http_methods(["GET", "POST"])
def person(request, pk):
    """Ba phần: quyền, việc rủi ro, tài khoản."""
    member = _member(pk)
    given = request.POST if request.method == "POST" else request.GET
    tab = given.get("muc") if given.get("muc") in ("rui-ro", "tai-khoan") else "quyen"
    places = PersonForm.PLACES
    only = places if tab == "quyen" else {"name", "email", "job", "ends_on"}
    form = PersonForm(request.POST or None, instance=member, only=only)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            if tab == "tai-khoan":
                user = member.user
                user.first_name, user.email = form.cleaned_data["name"], form.cleaned_data["email"]
                user.save(update_fields=["first_name", "email"])
        messages.success(request, "Đã lưu. Có hiệu lực từ lần mở trang tiếp theo.")
        return redirect(f"{reverse('nhan-su-xem', args=[pk])}?muc={tab}")
    context = {"member": member, "form": form, "tab": tab}
    context |= {"own": member.own.live().order_by("code"), "invite": member.user.invites.first()}
    if tab == "rui-ro":
        base = member.role.risks
        now = base | {row.code[1:]: row.level for row in context["own"] if row.is_risk}
        context["risks"] = grid.risk_rows(now, base)
    elif tab == "tai-khoan":
        user = member.user
        context["has_code"] = mfa.totp_device(user) is not None
        context["passkeys"] = Passkey.objects.filter(user=user).count()
    else:
        context |= _boxes(form) | _rights(request, member)
        context["menu"] = menu.groups("", member.user)
        context["others"] = _people().exclude(pk=pk).order_by("user__first_name")
    return _page(request, "nhan-su", "access/person.html", **context)


def _places(member):
    return list(Site.objects.all() if member.is_everywhere else member.sites.all())


def _tables(member, site):
    """(mức đang có, mức gốc) ở mọi chi nhánh được giao hoặc riêng một chi nhánh."""
    rows = [row for row in member.own.live() if not row.is_risk]
    whole = member.role.levels | {row.code: row.level for row in rows if row.site_id is None}
    if site is None:
        return whole, member.role.levels
    return whole | {row.code: row.level for row in rows if row.site_id == site.pk}, whole


def _rights(request, member):
    places = _places(member)
    # Quyền riêng ở chi nhánh chưa giao vẫn phải thấy được, để còn gỡ.
    extra = member.own.live().exclude(site=None).values_list("site_id", flat=True)
    places += [site for site in Site.objects.filter(pk__in=extra) if site not in places]
    wanted = id_param(request, "o")
    site = next((row for row in places if row.pk == wanted), None)
    now, base = _tables(member, site)
    own = member.own.live().exclude(code__startswith="!")
    return {
        "site": site,
        "places": [
            {"site": place, "count": sum(row.site_id == place.pk for row in own)}
            for place in places
        ],
        "own_everywhere": sum(row.site_id is None for row in own),
        "sections": grid.level_rows(now, base, is_site=site is not None),
        "summary": grid.summary(now),
        "until": next((row.until for row in own if row.until), None),
        **_grid_words(),
    }


def _grid_words():
    return {"columns": grid.COLUMNS, "tasks": TASKS, "task_level": DELETE}


def _until(request):
    value = parse_date(request.POST.get("until") or "") if request.POST.get("until") else None
    if value and value < timezone.localdate():
        raise ValueError
    return value


@require_POST
@transaction.atomic
def person_rights(request, pk):
    """Lưu bảng ô kiểm hoặc phần việc rủi ro. Chỉ giữ dòng khác với mức gốc."""
    member = get_object_or_404(Member.objects.select_for_update(), pk=pk)
    back = reverse("nhan-su-xem", args=[pk])
    try:
        until = _until(request)
    except ValueError:
        messages.error(request, "Ngày thu quyền riêng đã qua hoặc chưa đúng")
        return redirect(back)
    if "bo-het" in request.POST:
        _delete(member.own.all())
        messages.success(request, "Đã bỏ hết quyền riêng, trở lại đúng vai trò")
        return redirect(back)
    if request.POST.get("muc") == "rui-ro":
        wanted = {f"!{code}": level for code, level in grid.read_risks(request.POST).items()}
        base = {f"!{code}": member.role.risks.get(code, 0) for code in RISKS}
        _put(member, None, wanted, base, until)
        messages.success(request, "Đã lưu phần việc rủi ro")
        return redirect(f"{back}?muc=rui-ro")
    site_id = id_param(request, "o", request.POST)
    site = get_object_or_404(Site, pk=site_id) if site_id is not None else None
    _, base = _tables(member, site)
    _put(member, site, grid.read_levels(request.POST, site is not None), base, until)
    messages.success(request, "Đã lưu quyền. Có hiệu lực từ lần mở trang tiếp theo.")
    return redirect(f"{back}?o={site.pk}" if site else back)


def _delete(rows):
    # Từng dòng một để nhật ký kiểm toán ghi đủ.
    for row in rows:
        row.delete()


def _put(member, site, wanted, base, until):
    old = {row.code: row for row in member.own.filter(site=site)}
    for code, level in wanted.items():
        row = old.get(code)
        if level == min(base.get(code, 0), PARTS[code].top if code in PARTS else 9):
            if row:
                row.delete()
        elif row is None:
            Own.objects.create(member=member, site=site, code=code, level=level, until=until)
        elif (row.level, row.until) != (level, until):
            row.level, row.until = level, until
            row.save()


@require_POST
@transaction.atomic
def person_copy(request, pk):
    """Lấy vai trò, quyền riêng chung, việc rủi ro của người khác. Không lấy chi nhánh."""
    member = get_object_or_404(Member.objects.select_for_update(), pk=pk)
    other = get_object_or_404(Member, pk=id_param(request, "tu", request.POST))
    if other.pk != member.pk:
        member.role = other.role
        member.save()
        _delete(member.own.filter(site=None))
        for row in other.own.live().filter(site=None):
            Own.objects.create(member=member, code=row.code, level=row.level, until=row.until)
        messages.success(request, f"Đã chép quyền của {other.user.shown_name}")
    return redirect("nhan-su-xem", pk)


def _end_everything(user, reason):
    """Kết thúc mọi phiên đăng nhập, mọi quyền chạy lệnh đang mở."""
    Member.objects.filter(user=user).update(signed_out_at=timezone.now())
    grants.end(Grant.objects.filter(user=user), reason)


@require_POST
def person_invite(request, pk):
    member = _member(pk)
    if not DeliverySettings.load().can_mail:
        messages.error(request, "Khai hộp thư Gmail ở Kênh gửi trước")
    elif member.is_over:
        messages.error(request, "Tài khoản đã hết hạn, gia hạn trước khi gửi thư")
    else:
        _end_everything(member.user, "Đặt lại mật khẩu")
        invites.send(member.user, request.user, with_mfa="mfa" in request.POST)
        messages.success(request, f"Đang gửi thư tới {member.user.email}. Thư cũ hết dùng được.")
    return redirect(f"{reverse('nhan-su-xem', args=[pk])}?muc=tai-khoan")


@require_POST
def person_toggle(request, pk):
    member = _member(pk)
    user, back = member.user, f"{reverse('nhan-su-xem', args=[pk])}?muc=tai-khoan"
    if "dang-xuat" in request.POST:
        _end_everything(user, "Quản trị viên kết thúc phiên")
        record(AuditEvent.Action.LOGOUT, f"Kết thúc mọi phiên của {user}", obj=user)
        messages.success(request, "Đã kết thúc mọi phiên đăng nhập")
        return redirect(back)
    if member.activated_at is None:
        messages.error(request, "Tài khoản này chưa kích hoạt. Muốn dùng thì gửi lại thư")
        return redirect(back)
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    if not user.is_active:
        _end_everything(user, "Tài khoản bị khoá")
        user.invites.filter(used_at=None).update(expires_at=timezone.now(), sealed_text="")
    what = "Mở khoá" if user.is_active else "Khoá"
    record(AuditEvent.Action.UPDATE, f"{what} tài khoản {user}", obj=user)
    messages.success(request, f"Đã {what.lower()} tài khoản")
    return redirect(back)


# Vai trò


@never_cache
@require_http_methods(["GET", "POST"])
def roles(request):
    rows = list(Role.objects.annotate(size=Count("members")).order_by("position", "pk"))
    wanted = id_param(request, "vai-tro", request.POST if request.method == "POST" else None)
    role = next((row for row in rows if row.pk == wanted), rows[0])
    form = RoleForm(request.POST or None, instance=role)
    if "ve-goc" in request.POST:
        _reset(role)
        messages.success(request, f"Vai trò {role} đã về mức ban đầu")
        return redirect(f"{reverse('vai-tro')}?vai-tro={role.pk}")
    if request.method == "POST" and form.is_valid():
        role = form.save(commit=False)
        role.levels, role.risks = grid.read_levels(request.POST), grid.read_risks(request.POST)
        role.save()
        messages.success(request, f"Đã lưu vai trò {role}, áp dụng cho {role.size} người")
        return redirect(f"{reverse('vai-tro')}?vai-tro={role.pk}")
    return _page(
        request,
        "vai-tro",
        "access/roles.html",
        rows=rows,
        role=role,
        form=form,
        is_comparing="so" in request.GET,
        sections=grid.level_rows(role.levels),
        risks=grid.risk_rows(role.risks),
        summary=grid.summary(role.levels),
        **(_compare(rows) if "so" in request.GET else {}),
        **_grid_words(),
    )


def _reset(role):
    for code, _, _, levels, risks in ROLES:
        if code == role.code:
            role.levels, role.risks = levels, risks
            role.save()


def _compare(rows):
    names = dict(grid.LEVELS)

    def level(role, part):
        now = min(role.levels.get(part.code, 0), part.top)
        return now, names[now]

    choices = dict(grid.CHOICES)
    return {
        "compared": [
            (title, [(part.name, [level(role, part) for role in rows]) for part in parts])
            for title, parts in grid.GROUPS
        ],
        "compared_risks": [
            (
                name,
                [
                    ((0, 1, 4)[now], choices[now])
                    for now in (row.risks.get(code, 0) for row in rows)
                ],
            )
            for code, (name, _) in RISKS.items()
        ],
    }


@require_POST
def role_new(request):
    """Vai trò mới bắt đầu từ bảng của vai trò đang xem."""
    source = get_object_or_404(Role, pk=id_param(request, "tu", request.POST))
    form = RoleForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(form.errors.get("name", ["Tên vai trò chưa đúng"])))
        return redirect(f"{reverse('vai-tro')}?vai-tro={source.pk}")
    last = Role.objects.order_by("-pk").first()
    role = form.save(commit=False)
    role.code, role.position = f"rieng-{last.pk + 1}", last.pk + 1
    role.levels, role.risks = source.levels, source.risks
    role.save()
    messages.success(request, f"Đã thêm vai trò {role}, đang giống {source}")
    return redirect(f"{reverse('vai-tro')}?vai-tro={role.pk}")


@require_POST
def role_delete(request, pk):
    role = get_object_or_404(Role, pk=pk)
    if role.is_built_in:
        messages.error(request, "Vai trò có sẵn thì không xoá được, chỉ sửa được quyền")
        return redirect("vai-tro")
    try:
        role.delete()
        messages.success(request, f"Đã xoá vai trò {role}")
    except ProtectedError:
        messages.error(request, "Còn người đang giữ vai trò này, đổi vai trò cho họ trước")
    return redirect("vai-tro")


# Chi nhánh


@never_cache
@require_safe
def branches(request):
    """Mã, tên từng chi nhánh, ai được giao."""
    return _page(
        request,
        "chi-nhanh",
        "access/branches.html",
        rows=_sites().prefetch_related("members__user"),
        everywhere=_people().filter(is_everywhere=True),
    )


# Xin duyệt, duyệt


def open_url(ask):
    """Chỗ bấm để làm tiếp việc vừa được duyệt. File tải bằng nút thì mở trang có nút đó."""
    match = resolve(ask.path.split("?")[0])
    page = PAGES.get(match.url_name)
    if page is None:
        return ask.path
    return reverse(page, kwargs=match.kwargs) if match.kwargs else reverse(page)


@never_cache
@require_http_methods(["GET", "POST"])
def ask(request):
    ticket = request.POST.get("viec") or request.GET.get("viec", "")
    try:
        data = read_ticket(ticket, request.user)
    except signing.BadSignature:
        messages.error(request, "Trang xin duyệt đã quá hạn, mở lại việc cần làm")
        return redirect("cho-duyet")
    form = ReasonForm(request.POST or None)
    same = {"risk": data["r"], "path": data["p"]}
    current = request.user.asks.filter(**same).first()
    if current and current.is_live:
        messages.info(request, "Việc này đã xin rồi")
        return redirect("cho-duyet")
    if request.method == "POST" and form.is_valid():
        row = Ask.objects.create(
            user=request.user,
            what=data["w"],
            site_id=data["s"],
            reason=form.cleaned_data["reason"],
            **same,
        )
        record(AuditEvent.Action.CREATE, f"Xin duyệt: {row}, lý do: {row.reason}"[:255], obj=row)
        asked.send(sender=Ask, ask=row)
        messages.success(request, "Đã gửi yêu cầu. Trang này báo ngay khi có người duyệt.")
        return redirect("cho-duyet")
    name, note = RISKS[data["r"]]
    context = {"form": form, "ticket": ticket, "name": name, "note": note, "what": data["w"]}
    return render(request, "access/ask.html", context)


@never_cache
@require_safe
def asks(request):
    """Yêu cầu người này duyệt được, yêu cầu của chính họ."""
    mine = list(request.user.asks.select_related("by", "site")[:SHOWN_ASKS])
    for row in mine:
        row.url = open_url(row) if row.state == Ask.State.YES and row.is_live else ""
    done = Ask.objects.exclude(state=Ask.State.WAITING).select_related("user", "by", "site")
    if not request.access.rights.is_super:
        done = done.filter(by=request.user)
    return _page(
        request,
        "cho-duyet",
        "access/asks.html",
        rows=waiting_for(request.user),
        mine=mine,
        has_open=any(row.state == Ask.State.WAITING and row.is_live for row in mine),
        done=done.order_by("-answered_at")[:SHOWN_ASKS],
        minutes=int(Ask.LIFE.total_seconds() // 60),
    )


@require_POST
@transaction.atomic
def ask_answer(request, pk):
    row = get_object_or_404(Ask.objects.select_for_update().select_related("user"), pk=pk)
    if row.user_id == request.user.pk or row.pk not in {
        item.pk for item in waiting_for(request.user)
    }:
        if row.state != Ask.State.WAITING or not row.is_live:
            messages.info(request, "Yêu cầu này đã có người trả lời hoặc đã hết hạn")
            return redirect("cho-duyet")
        raise PermissionDenied
    now, is_yes = timezone.now(), "duyet" in request.POST
    row.state = Ask.State.YES if is_yes else Ask.State.NO
    row.by, row.answered_at = request.user, now
    row.answer = text_param(request, "tra-loi", 300, request.POST)
    row.expires_at = now + Ask.LIFE if is_yes else None
    row.save()
    word = "Duyệt" if is_yes else "Từ chối"
    record(AuditEvent.Action.UPDATE, f"{word} yêu cầu của {row.user}: {row}"[:255], obj=row)
    approved.send(sender=Ask, ask=row)
    messages.success(request, "Đã duyệt, dùng được trong 30 phút" if is_yes else "Đã từ chối")
    return redirect("cho-duyet")


# Nhân viên tự làm


@login_not_required
@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def activate(request, token):
    """Hai bước: mật khẩu tạm, mật khẩu mới. Cài MFA là trang có sẵn ngay sau đó."""
    invite = invites.find(token)
    if invite is None:
        return render(request, "access/activate.html", {"is_dead": True}, status=404)
    user = invite.user
    is_second = request.session.get(ACTIVATING) == invite.pk
    if is_second:
        form = NewPasswordForm(user, request.POST or None)
        if request.method == "POST" and form.is_valid():
            if not invites.accept(invite, form.cleaned_data["new"]):
                raise Http404
            del request.session[ACTIVATING]
            request.session.cycle_key()
            request.session[PENDING] = {"user": user.pk, "at": time.time(), "next": ""}
            record(AuditEvent.Action.UPDATE, f"Kích hoạt tài khoản {user}", obj=user, actor=user)
            joined.send(sender=Member, user=user)
            return redirect("nhap-ma" if mfa.totp_device(user) else "cai-mfa")
    else:
        form = TemporaryForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            if is_locked(request, user.get_username()):
                form.add_error(None, LOCKED)
            elif user.check_password(form.cleaned_data["password"].strip()):
                request.session.cycle_key()
                request.session[ACTIVATING] = invite.pk
                return redirect(request.path)
            else:
                fail(request, user, "Sai mật khẩu tạm khi kích hoạt")
                form.add_error("password", "Mật khẩu tạm chưa đúng, xem lại trong email")
    context = {"form": form, "person": user, "step": 2 if is_second else 1}
    return render(request, "access/activate.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def notice(request):
    """Bước cuối: báo rõ là quản trị viên xem được các cuộc trò chuyện với trợ lý AI."""
    member = request.access.rights.member
    if member is None or member.told_at:
        return redirect("home")
    if request.method == "POST":
        Member.objects.filter(pk=member.pk).update(told_at=timezone.now())
        summary = "Đã đọc thông báo về việc kiểm tra trò chuyện"
        record(AuditEvent.Action.VIEW, summary, obj=member)
        return redirect("home")
    return render(request, "access/notice.html", {"step": 4})
