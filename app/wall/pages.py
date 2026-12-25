"""Trang quản lý trong EveSystem: hai màn hình, phiên đang chạy, tài khoản chỉ xem."""

from base64 import b32encode

import segno
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts import mfa
from accounts.forms import CodeForm
from accounts.proof import ProofForm, prove
from audit.log import record
from audit.models import AuditEvent
from core.params import id_param
from inventory.models import Site
from monitor.pages import data_page
from monitor.prometheus import PrometheusDown

from . import feed, sessions
from .blocks import Source
from .blocks import render as draw
from .forms import NewPasswordForm, NewViewerForm, ScreenForm, ViewerForm
from .layout import KINDS, PRESETS, boxes
from .models import NUMBERS, Viewer, WallSession
from .views import set_cookie


def _number(number):
    if number not in NUMBERS:
        raise Http404
    return number


@never_cache
@require_safe
def screen_list(request):
    screens = [feed.screen_of(number) for number in NUMBERS]
    context = {
        "screens": [(screen, boxes(screen.layout)) for screen in screens],
        "running": sessions.running(),
        "viewers": Viewer.objects.select_related("user"),
    }
    return render(request, "wall/list.html", context)


@require_POST
def screen_open(request, number):
    """Quản trị viên đã đăng nhập kèm MFA mở thẳng màn hình. Phiên này chỉ xem, tách riêng."""
    _number(number)
    try:
        session = sessions.current(request)
        if session.is_recent:
            return redirect("man-hinh", number)
    except sessions.Refused:
        pass
    token = sessions.start(request, request.user, by_admin=True)
    return set_cookie(redirect("man-hinh", number), token)


@never_cache
@require_http_methods(["GET", "POST"])
def screen_edit(request, number):
    screen = feed.screen_of(_number(number))
    form = ScreenForm(request.POST or None, instance=screen)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Đã lưu {screen}. Màn hình đang mở tự đổi trong 5 giây.")
        return redirect("man-hinh-xem", number)
    kinds = [
        {
            "id": kind.key,
            "title": kind.title,
            "group": kind.group,
            "size": kind.size,
            "least": kind.least,
            "most": kind.most,
        }
        for kind in KINDS.values()
    ]
    context = {
        "screen": screen,
        "form": form,
        "kinds": kinds,
        "icons": KINDS.values(),
        "presets": [{"id": key, "title": title, "layout": rows} for key, title, rows in PRESETS],
        "numbers": NUMBERS,
    }
    return render(request, "wall/edit.html", context)


@data_page
def block_view(request, key):
    """Nội dung một khối để xem trước lúc sắp xếp."""
    kind = KINDS.get(key)
    if kind is None:
        raise Http404
    w, h = id_param(request, "w") or kind.size[0], id_param(request, "h") or kind.size[1]
    if not (kind.least[0] <= w <= kind.most[0] and kind.least[1] <= h <= kind.most[1]):
        raise Http404
    site = Site.objects.filter(pk=id_param(request, "dia-diem")).first()
    try:
        return HttpResponse(draw(Source(site), key, w, h))
    except PrometheusDown:
        return HttpResponse(f"<h2>{kind.title}</h2><p>Chưa đọc được số liệu.</p>")


@require_POST
def session_end(request, pk):
    session = get_object_or_404(WallSession.objects.select_related("user"), pk=pk)
    sessions.end(session, f"{request.user} bấm Ngắt", request, actor=request.user)
    messages.success(request, "Đã ngắt. Màn hình đó về trang đăng nhập trong 5 giây.")
    return redirect("man-hinh-ds")


# Tài khoản chỉ xem


def _viewer(pk):
    return get_object_or_404(Viewer.objects.select_related("user"), pk=pk)


@never_cache
@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def viewer_new(request):
    form = NewViewerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # is_active=False: trang đăng nhập thường luôn từ chối tài khoản này.
            user = get_user_model()(username=form.cleaned_data["username"], is_active=False)
            user.set_password(form.cleaned_data["password"])
            user.save()
            form.instance.user = user
            form.instance.created_by = request.user
            form.save()
        messages.success(request, f"Đã tạo tài khoản {user}. Quét mã MFA để dùng được.")
        return redirect("man-hinh-mfa", user.pk)
    return render(request, "wall/viewer_new.html", {"form": form})


@never_cache
@require_http_methods(["GET", "POST"])
def viewer_edit(request, pk):
    viewer = _viewer(pk)
    form = ViewerForm(request.POST or None, instance=viewer)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Đã lưu. Máy nằm ngoài IP được phép bị ngắt trong 5 giây.")
        return redirect(viewer)
    context = {
        "viewer": viewer,
        "form": form,
        "has_code": mfa.totp_device(viewer.user) is not None,
        "running": sessions.running().filter(user=viewer.user),
    }
    return render(request, "wall/viewer.html", context)


@never_cache
@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def viewer_password(request, pk):
    viewer = _viewer(pk)
    form = NewPasswordForm(request.POST or None, user=viewer.user)
    if request.method == "POST" and form.is_valid():
        viewer.user.set_password(form.cleaned_data["password"])
        viewer.user.save(update_fields=["password"])
        record(AuditEvent.Action.UPDATE, f"Đổi mật khẩu tài khoản màn hình {viewer}", obj=viewer)
        messages.success(request, "Đã đổi mật khẩu. Màn hình đang dùng phải đăng nhập lại.")
        return redirect(viewer)
    context = {"viewer": viewer, "form": form, "title": "Đổi mật khẩu", "button": "Đổi mật khẩu"}
    return render(request, "wall/viewer_step.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def viewer_mfa(request, pk):
    """Cài hoặc cài lại MFA. Mã QR chỉ hiện cho quản trị viên, không hiện ở trang của màn hình."""
    viewer = _viewer(pk)
    user, old = viewer.user, mfa.totp_device(viewer.user)
    device = mfa.pending_device(user)
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if problem := mfa.wait_text(device):
            form.add_error("code", problem)
        elif verified := mfa.check(user, device, form.cleaned_data["code"]):
            with transaction.atomic():
                if old:
                    old.delete()
                verified.confirmed = True
                verified.save(update_fields=["confirmed"])
                viewer.needs_code = True
                viewer.save()
            what = "Cài lại" if old else "Cài"
            record(AuditEvent.Action.MFA, f"{what} MFA cho tài khoản màn hình {viewer}", obj=viewer)
            messages.success(request, "Đã cài MFA. Tài khoản này đăng nhập được rồi.")
            return redirect(viewer)
        else:
            form.add_error("code", "Mã chưa đúng. Kiểm tra giờ trên điện thoại rồi thử lại.")
    qr = segno.make(device.config_url, error="m").svg_data_uri(scale=5, border=3, light="#fff")
    key = b32encode(device.bin_key).decode().rstrip("=")
    context = {
        "viewer": viewer,
        "form": form,
        "qr": qr,
        "key": " ".join(key[i : i + 4] for i in range(0, len(key), 4)),
        "again": old is not None,
    }
    return render(request, "wall/viewer_mfa.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def viewer_mfa_off(request, pk):
    """Bỏ mã MFA cho máy phát không có người ngồi: phải giới hạn IP, phải có mã của quản trị."""
    viewer = _viewer(pk)
    if not viewer.needs_code:
        return redirect(viewer)
    if not viewer.is_narrow:
        messages.error(request, "Giới hạn IP trước, dải rộng nhất là /24, rồi mới tắt được MFA.")
        return redirect(viewer)
    form = ProofForm(request, request.user)
    if request.method == "POST" and form.is_valid() and prove(form, "tắt MFA của màn hình"):
        viewer.needs_code = False
        viewer.save()
        record(AuditEvent.Action.MFA, f"Tắt MFA của tài khoản màn hình {viewer}", obj=viewer)
        messages.success(request, "Đã tắt MFA. Chỉ các IP đã khai mới đăng nhập được.")
        return redirect(viewer)
    context = {
        "viewer": viewer,
        "form": form,
        "title": "Tắt MFA",
        "button": "Tắt MFA của tài khoản này",
        "about": "Sau khi tắt, ai ngồi ở máy có IP đã khai mà biết mật khẩu thì mở được màn hình."
        " Nhập mã MFA của chính anh để xác nhận.",
    }
    return render(request, "wall/viewer_step.html", context)


@require_POST
def viewer_toggle(request, pk):
    viewer = _viewer(pk)
    viewer.is_on = not viewer.is_on
    viewer.save()
    now = "dùng lại được" if viewer.is_on else "ngừng dùng, màn hình đang mở bị ngắt"
    messages.success(request, f"Tài khoản {viewer} {now}.")
    return redirect(viewer)
