"""Chặn trang theo quyền. Quyền cần có của từng địa chỉ ở access/needs.py."""

from urllib.parse import urlencode

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from psycopg.errors import InsufficientPrivilege, UniqueViolation

from . import scope
from .guard import Guard, NeedsApproval
from .needs import EXPORTS, NEEDS, OPEN, OWN, SUPER, need_of
from .trim import trim

SAFE = ("GET", "HEAD", "OPTIONS")


class AccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        guard = None
        try:
            response = self.get_response(request)
        finally:
            if guard := getattr(request, "access", None):
                guard.leave()
        if guard is None or guard.rights.is_super:
            return response
        return trim(response, guard, request)

    def process_view(self, request, view, args, kwargs):
        name = request.resolver_match.url_name
        if name in OPEN:
            return None
        request.access = guard = Guard(request.user)
        member = guard.rights.member
        if member and member.told_at is None and name not in ("thong-bao", "dang-xuat"):
            return redirect("thong-bao")
        if name in OWN:
            guard.enter(guard.rights.places)
            return None
        if guard.rights.is_super and (name in NEEDS or name in SUPER):
            return None
        if name not in NEEDS:
            raise PermissionDenied
        need = need_of(name, request.method not in SAFE)
        sites = guard.rights.sites(need.part, need.level)
        if sites is not None and (need.is_whole or not sites) or not guard.has_also(name):
            if name == "home":
                return redirect("them")
            raise PermissionDenied
        guard.enter(sites)
        if name in EXPORTS:
            try:
                guard.export(request, EXPORTS[name])
            except NeedsApproval as error:
                # Lỗi ở bước này không đi qua process_exception.
                return self.process_exception(request, error)
        return None

    def process_exception(self, request, error):
        guard = getattr(request, "access", None)
        if guard is None or guard.rights.is_super:
            return None
        if isinstance(error, NeedsApproval):
            url = f"{reverse('xin-duyet')}?{urlencode({'viec': error.ticket})}"
            response = redirect(url)
            if request.headers.get("HX-Request"):
                response = render(request, "access/ask_link.html", {"url": url})
            return response
        if not scope.is_limited():
            return None
        if isinstance(error, ObjectDoesNotExist):
            # Thứ đang mở trỏ tới dữ liệu của chi nhánh khác.
            raise Http404 from error
        cause = error.__cause__
        if isinstance(cause, InsufficientPrivilege):
            raise PermissionDenied from error
        if isinstance(error, IntegrityError) and isinstance(cause, UniqueViolation):
            return render(request, "access/taken.html", status=409)
        return None
