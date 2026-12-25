"""Trang mà máy phát mở. Không dùng phiên quản trị, xem wall/sessions.py."""

from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.middleware import quiet

from . import feed, sessions
from .forms import WallLoginForm
from .models import NUMBERS


def set_cookie(response, token):
    """Không đặt hạn: đóng trình duyệt là mất. Strict nên trang ngoài không gửi kèm được."""
    response.set_cookie(sessions.COOKIE, token, secure=True, httponly=True, samesite="Strict")
    return response


@login_not_required
@never_cache
@sensitive_post_parameters("password", "code")
@require_http_methods(["GET", "POST"])
def wall_login(request):
    form = WallLoginForm(request.POST or None, initial={"number": request.GET.get("so")})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            user = sessions.sign_in(request, data["username"], data["password"], data["code"])
        except sessions.Refused as refusal:
            form.add_error(None, str(refusal))
        else:
            token = sessions.start(request, user)
            return set_cookie(redirect("man-hinh", data["number"]), token)
    return render(request, "wall/login.html", {"form": form, "why": request.GET.get("vi-sao")})


def _to_login(number, reason=""):
    response = redirect("man-hinh-vao")
    response["Location"] += f"?so={number}" + ("&vi-sao=het" if reason else "")
    response.delete_cookie(sessions.COOKIE, samesite="Strict")
    # Trình duyệt bỏ qua lệnh xoá cookie __Host- nếu thiếu Secure.
    response.cookies[sessions.COOKIE]["secure"] = True
    return response


@login_not_required
@never_cache
@quiet
@require_safe
def wall_page(request, number):
    if number not in NUMBERS:
        raise Http404
    try:
        session = sessions.current(request)
        key = sessions.new_page(session, number)
    except sessions.Refused as refusal:
        return _to_login(number, str(refusal))
    return render(request, "wall/screen.html", {"number": number, "key": key})


@login_not_required
@never_cache
@quiet
@require_safe
def wall_feed(request):
    try:
        page = sessions.touch(request)
    except sessions.Refused:
        return JsonResponse({}, status=401)
    return JsonResponse(feed.read(page.number))


@login_not_required
@never_cache
@quiet
# Trang chạy nhiều ngày nên không giữ được mã CSRF. Khoá X-Eve-Khoa chỉ trang này mới có.
@csrf_exempt
@require_POST
def wall_logout(request):
    try:
        page = sessions.touch(request)
    except sessions.Refused:
        return HttpResponse(status=401)
    sessions.end(page.session, "Bấm Thoát trên màn hình", request)
    response = HttpResponse(status=204)
    response.delete_cookie(sessions.COOKIE, samesite="Strict")
    response.cookies[sessions.COOKIE]["secure"] = True
    return response
