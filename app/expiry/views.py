from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.params import choice_param, query_without_page
from core.stats import stat
from inventory.models import Device

from .forms import ExpiryForm, RenewForm
from .items import KINDS, due_soon, items
from .models import Expiry

PER_PAGE = 50
PERIODS = [
    ("60-ngay", "Trong 60 ngày"),
    ("qua-han", "Đã quá hạn"),
    ("ngung", "Đã ngừng theo dõi"),
]


def _stats(found):
    past = sum(item.left < 0 for item in found)
    week = sum(0 <= item.left <= 7 for item in found)
    month = sum(7 < item.left <= 30 for item in found)
    later = sum(30 < item.left <= 60 for item in found)
    none = "không có mục nào"
    return [
        stat(
            "bad",
            "Đã quá hạn",
            past,
            "gia hạn hoặc ngừng theo dõi" if past else none,
            "danger" if past else "ok",
            "?thoi-gian=qua-han" if past else "",
        ),
        stat("warn", "Còn 7 ngày", week, "làm ngay" if week else none, "danger" if week else "ok"),
        stat(
            "clock",
            "Còn 30 ngày",
            month,
            "lên kế hoạch" if month else none,
            "warning" if month else "ok",
        ),
        stat(
            "today",
            "Còn 60 ngày",
            later,
            "chuẩn bị ngân sách" if later else none,
            url="?thoi-gian=60-ngay",
        ),
        stat("expiry", "Đang theo dõi", len(found), "tính cả bảo hành thiết bị"),
    ]


@never_cache
@require_safe
def expiry_list(request):
    kind = choice_param(request, "loai", dict(KINDS))
    period = choice_param(request, "thoi-gian", dict(PERIODS))
    if period in ("60-ngay", "qua-han"):
        found = [item for item in due_soon() if not kind or item.kind == kind]
        found = [item for item in found if (item.left < 0) == (period == "qua-han")]
    else:
        found = items(kind=kind, active=period != "ngung")
    return render(
        request,
        "expiry/expiry_list.html",
        {
            "stats": _stats(items()),
            "page": Paginator(found, PER_PAGE).get_page(request.GET.get("trang")),
            "kinds": KINDS,
            "periods": PERIODS,
            "kind": kind,
            "period": period,
            "filtering": bool(kind or period),
            "query": query_without_page(request),
        },
    )


@never_cache
@require_http_methods(["GET", "POST"])
def expiry_edit(request, pk=None):
    expiry = get_object_or_404(Expiry, pk=pk) if pk else None
    name = expiry.name if expiry else ""
    form = ExpiryForm(request.POST or None, instance=expiry)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Đã lưu {saved.name}")
        return redirect("het-han")
    return render(
        request, "expiry/expiry_form.html", {"form": form, "expiry": expiry, "name": name}
    )


@require_POST
def expiry_toggle(request, pk):
    expiry = get_object_or_404(Expiry, pk=pk)
    expiry.is_active = request.POST.get("theo-doi") == "1"
    expiry.save()
    state = "đang được theo dõi" if expiry.is_active else "đã ngừng theo dõi"
    messages.success(request, f"{expiry.name} {state}")
    return redirect("het-han")


@never_cache
@require_http_methods(["GET", "POST"])
def renew(request, pk, warranty=False):
    """Đổi ngày hết hạn sau khi gia hạn. Ngày cũ nằm trong nhật ký kiểm toán."""
    model, field = (Device, "warranty_until") if warranty else (Expiry, "expires_on")
    with transaction.atomic():
        row = get_object_or_404(
            model.objects.select_for_update().filter(**{f"{field}__isnull": False}), pk=pk
        )
        current = getattr(row, field)
        form = RenewForm(request.POST or None, current=current)
        if request.method == "POST" and form.is_valid():
            setattr(row, field, form.cleaned_data["day"])
            row.save()
            name = f"bảo hành {row.name}" if warranty else row.name
            messages.success(request, f"Đã gia hạn {name} tới {form.cleaned_data['day']:%d/%m/%Y}")
            return redirect("het-han")
    left = (current - timezone.localdate()).days
    context = {"form": form, "row": row, "current": current, "warranty": warranty, "left": left}
    return render(request, "expiry/renew.html", context)
