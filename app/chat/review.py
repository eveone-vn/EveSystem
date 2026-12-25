"""Super Admin xem lại trò chuyện của các tài khoản bên dưới, lấy lại cuộc đã xoá.

Chỉ xem. Lần mở nào cũng ghi vào nhật ký kiểm toán. Không thấy trò chuyện của Super Admin khác.
"""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from accounts.roles import super_admin_only
from audit.log import record
from audit.models import AuditEvent
from core.params import id_param, query_without_page, text_param

from . import actions, listing
from .models import KEEP_DELETED, Chat, Turn

PER_PAGE = 20
VIEW = AuditEvent.Action.VIEW


def _below(user):
    """Cuộc của mọi tài khoản không phải Super Admin, gồm cả cuộc đã xoá."""
    return Chat.every.filter(user__is_superuser=False).exclude(user=user)


def _reachable(user):
    """Thùng rác có thêm cuộc của chính mình."""
    return Chat.every.filter(Q(user__is_superuser=False) | Q(user=user))


def _paged(request, rows):
    return Paginator(rows, PER_PAGE).get_page(request.GET.get("trang"))


@super_admin_only
@never_cache
@require_safe
def home(request):
    """Các tài khoản có trò chuyện. Chọn một tài khoản thì hiện các cuộc của người đó."""
    counted = {
        row["user"]: row
        for row in _below(request.user)
        .filter(deleted_at=None)
        .values("user")
        .annotate(count=Count("pk"), last=Max("updated_at"))
        .order_by()
    }
    people = [
        counted[person.pk] | {"user": person}
        for person in get_user_model().objects.filter(pk__in=counted).order_by("username")
    ]
    person, page, text = None, None, text_param(request, "tim")
    if (pk := id_param(request, "tai-khoan")) in counted:
        person = get_object_or_404(get_user_model(), pk=pk)
        rows = Chat.objects.filter(user=person)
        record(VIEW, f"Danh sách trò chuyện của {person.get_username()}")
        if text:
            page = _paged(request, listing.find(person, text)[0])
        else:
            page = _paged(request, rows.defer("labels").order_by("-updated_at"))
    context = {
        "people": people,
        "person": person,
        "page": page,
        "text": text,
        "query": query_without_page(request),
        "trash_count": _trash(request.user).count(),
    }
    return render(request, "chat/review/home.html", context)


def _trash(user):
    return _reachable(user).filter(deleted_at__isnull=False)


@super_admin_only
@never_cache
@require_safe
def trash(request):
    rows = _trash(request.user).select_related("user", "deleted_by").defer("labels")
    page = _paged(request, rows.order_by("-deleted_at"))
    others = {chat.user.get_username() for chat in page if chat.user_id != request.user.pk}
    if others:
        # Tên cuộc cũng là nội dung trò chuyện, nên xem danh sách này cũng phải để lại dấu.
        record(VIEW, f"Thùng rác trò chuyện của {', '.join(sorted(others))}"[:200])
    for chat in page:
        chat.gone_on = chat.deleted_at + KEEP_DELETED
        chat.days_left = max(0, (chat.gone_on - timezone.now()).days)
    context = {"page": page, "trash_count": page.paginator.count, "keep": KEEP_DELETED.days}
    return render(request, "chat/review/trash.html", context)


@super_admin_only
@never_cache
@require_safe
def chat_view(request, pk):
    chat = get_object_or_404(_reachable(request.user).select_related("user"), pk=pk)
    if chat.user_id != request.user.pk:
        # Không ghi tên cuộc vào nhật ký, tên cũng là nội dung trò chuyện.
        record(VIEW, f"Trò chuyện số {chat.pk} của {chat.user.get_username()}")
    elif chat.deleted_at is None:
        return redirect(chat)
    turns = Turn.every.filter(chat=chat).defer("image").prefetch_related("steps", "files")
    context = {"chat": chat, "turns": turns.order_by("pk"), "is_mine": chat.user == request.user}
    return render(request, "chat/review/chat.html", context)


@super_admin_only
@never_cache
@require_safe
def photo_view(request, pk):
    turns = Turn.every.select_related("chat__user")
    turn = get_object_or_404(turns, pk=pk, chat__in=_reachable(request.user))
    if not turn.image:
        raise Http404
    if turn.chat.user_id != request.user.pk:
        name = turn.chat.user.get_username()
        record(VIEW, f"Ảnh trong trò chuyện số {turn.chat_id} của {name}")
    return HttpResponse(turn.image, content_type="image/jpeg")


@super_admin_only
@require_POST
def bring_back(request, pk):
    chat = get_object_or_404(_trash(request.user).select_related("user"), pk=pk)
    actions.bring_back(chat)
    name = chat.user.get_username()
    record(AuditEvent.Action.UPDATE, f"Khôi phục trò chuyện số {chat.pk} của {name}")
    messages.success(request, f"Đã khôi phục, cuộc này trở lại danh sách của {name}")
    return redirect(reverse("tro-chuyen-thung-rac"))
