from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.roles import allows
from core.params import query_without_page

from . import summary
from .forms import HandoverForm, others
from .models import Handover, on_duty, waiting

PER_PAGE = 30
BUSY = "Đang có phiếu giao ca chờ nhận. Nhận hoặc thu hồi phiếu đó trước."


def _locked(pk):
    """Phiếu còn chờ nhận, khoá lại để hai người bấm cùng lúc không ghi đè nhau."""
    return Handover.objects.select_for_update().waiting().filter(pk=pk).first()


@never_cache
@require_safe
def shift_list(request):
    duty, wait = on_duty(), waiting()
    rows = Handover.objects.received().select_related("giver", "receiver")
    is_mine = duty is None or duty.receiver_id == request.user.pk
    page = Paginator(rows, PER_PAGE).get_page(request.GET.get("trang"))
    for row in page:
        row.is_open = row.is_for(request.user)
    return render(
        request,
        "shifts/shift_list.html",
        {
            "duty": duty,
            "wait": wait,
            "can_open": wait is not None and wait.is_for(request.user),
            "can_give": is_mine and wait is None and others(request.user).exists(),
            "can_take": wait is None and (duty is None or not is_mine),
            "is_alone": not others(request.user).exists(),
            "page": page,
            "query": query_without_page(request),
        },
    )


@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def shift_give(request, pk=None):
    """Lập phiếu, hoặc sửa phiếu của mình khi chưa ai nhận."""
    row = _locked(pk) if pk else None
    if pk and row is None:
        messages.error(request, "Phiếu này đã được nhận hoặc thu hồi nên không sửa được.")
        return redirect("giao-ca")
    if row and row.giver_id != request.user.pk:
        raise PermissionDenied
    duty, now = on_duty(), timezone.now()
    if row is None:
        if waiting():
            messages.error(request, BUSY)
            return redirect("giao-ca")
        if duty and duty.receiver_id != request.user.pk:
            messages.error(request, f"{duty.receiver.username} đang trực nên chỉ người đó giao ca.")
            return redirect("giao-ca")
    began_at = summary.start_of(duty, now)
    form = HandoverForm(request.POST or None, instance=row, giver=request.user)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        saved.giver, saved.began_at, saved.given_at = request.user, began_at, now
        saved.summary = summary.build(began_at, now)
        try:
            with transaction.atomic():
                saved.save()
        except IntegrityError:
            messages.error(request, BUSY)
            return redirect("giao-ca")
        messages.success(request, f"Đã giao ca, chờ {saved.receiver.username} xác nhận")
        return redirect(saved)
    draft = Handover(summary=summary.build(began_at, now))
    return render(
        request,
        "shifts/shift_form.html",
        {"form": form, "row": row, "began_at": began_at, "parts": draft.parts(request.user)},
    )


@require_POST
def shift_take(request):
    """Tự nhận ca khi ca trước không giao. Phiếu ghi rõ là không có người giao."""
    duty, now = on_duty(), timezone.now()
    if waiting():
        messages.error(request, BUSY)
    elif duty and duty.receiver_id == request.user.pk:
        messages.info(request, "Đang trực rồi")
    else:
        began_at = summary.start_of(duty, now)
        Handover.objects.create(
            receiver=request.user,
            began_at=began_at,
            given_at=now,
            received_at=now,
            summary=summary.build(began_at, now),
        )
        messages.success(request, "Đã nhận ca trực")
    return redirect("giao-ca")


@never_cache
@require_safe
def shift_page(request, pk):
    row = get_object_or_404(Handover.objects.select_related("giver", "receiver"), pk=pk)
    if not row.is_for(request.user):
        raise Http404
    return render(request, "shifts/shift_page.html", {"row": row, "parts": row.parts(request.user)})


@require_POST
@transaction.atomic
def shift_receive(request, pk):
    row = _locked(pk)
    if row is None:
        messages.error(request, "Phiếu này đã được nhận hoặc thu hồi.")
        return redirect("giao-ca")
    if row.receiver_id != request.user.pk:
        raise PermissionDenied
    row.received_at = timezone.now()
    row.save()
    messages.success(request, f"Đã nhận ca từ {row.giver.username}")
    return redirect(row)


@require_POST
@transaction.atomic
def shift_withdraw(request, pk):
    """Người giao thu hồi. Người có toàn quyền ở Bàn giao ca cũng thu hồi được, phòng khi người nhận
    nghỉ đột xuất.
    """
    row = _locked(pk)
    if row is None:
        messages.error(request, "Phiếu này đã được nhận hoặc thu hồi.")
    elif row.giver_id != request.user.pk and not allows(request.user, "gc", 4):
        raise PermissionDenied
    else:
        row.delete()
        messages.success(request, "Đã thu hồi phiếu giao ca")
    return redirect("giao-ca")
