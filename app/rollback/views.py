"""Theo dõi một lần hoàn tác, khôi phục."""

from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from monitor.pages import data_page

from .models import Rollback


def _context(pk):
    rows = Rollback.objects.select_related("device", "user", "entry", "copy", "before", "after")
    row = get_object_or_404(rows, pk=pk)
    return {"row": row, "lines": row.lines.all()}


@never_cache
@require_safe
def page(request, pk):
    return render(request, "rollback/page.html", _context(pk))


@data_page
def live(request, pk):
    """Trang đang mở gọi lại mỗi 2 giây. Xong thì bảo trình duyệt tải lại cả trang."""
    context = _context(pk)
    response = render(request, "rollback/live.html", context)
    if not context["row"].is_live:
        response["HX-Refresh"] = "true"
    return response
