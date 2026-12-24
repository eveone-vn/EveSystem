import ipaddress
from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from accounts.forms import CodeForm
from accounts.views import confirm_code
from audit.log import record
from audit.models import AuditEvent
from core.params import query_without_page
from inventory.models import Device
from monitor.pages import data_page
from security.models import CLOSED, Depth, Finding, ScanRange, ScanSettings, Source
from security.scope import Scope, consent_problem

from .forms import GreenboneForm
from .models import Greenbone, Scan, ScanHost
from .runner import enqueue, next_due

PER_PAGE = 20
HOSTS_PER_PAGE = 50
LOOKED = (ScanHost.State.DONE, ScanHost.State.PARTIAL)


def _unseen(scope, latest, today):
    """Thiết bị trong danh mục mà kết quả quét chưa nói được gì, kèm lý do."""
    ranges = [(ipaddress.ip_network(row.network), latest.get(row.pk)) for row in scope.ranges]
    looked = {
        (host.scan_id, host.ip)
        for host in ScanHost.objects.filter(scan__in=latest.values(), state__in=LOOKED)
    }
    found = []
    for device in Device.objects.filter(is_active=True).order_by("name"):
        if not device.mgmt_ip:
            found.append((device, "Chưa ghi IP quản trị"))
        elif problem := scope.outside(device.mgmt_ip, today):
            found.append((device, problem))
        else:
            address = ipaddress.ip_address(device.mgmt_ip)
            scan = next(scan for network, scan in ranges if address in network)
            if scan is None:
                found.append((device, "Dải này chưa quét xong lần nào"))
            elif (scan.pk, device.mgmt_ip) not in looked:
                day = timezone.localtime(scan.ended_at)
                found.append((device, f"Không trả lời lần quét ngày {day:%d/%m/%Y}"))
    return found


@data_page
def scan_list(request):
    scope, now = Scope.load(), timezone.localtime()
    active = {scan.range_id: scan for scan in Scan.objects.filter(state__in=Scan.ACTIVE)}
    done = Scan.objects.filter(state=Scan.State.DONE, range__isnull=False)
    latest = {scan.range_id: scan for scan in done.order_by("range_id", "-pk").distinct("range_id")}
    for row in scope.ranges:
        row.problem = consent_problem(row, now.date())
        row.active = active.get(row.pk)
        row.latest = latest.get(row.pk)
        row.due = None if row.problem else next_due(scope, row, now)
    history = (
        Scan.objects.select_related("user")
        .annotate(machines=Count("hosts"), weak=Sum("hosts__found", default=0))
        .order_by("-created_at", "-pk")
    )
    context = {
        "settings": scope.settings,
        "has_window": scope.next_open(now) is not None,
        "ranges": scope.ranges,
        "page": Paginator(history, PER_PAGE).get_page(request.GET.get("trang")),
        "query": query_without_page(request),
        "greenbone": Greenbone.load(),
        "unseen": _unseen(scope, latest, now.date()),
    }
    return render(request, "scans/list.html", context)


def _progress(scan):
    hosts = scan.hosts.aggregate(
        found=Count("pk"),
        left=Count("pk", filter=Q(state=ScanHost.State.FOUND)),
        deep=Count("pk", filter=~Q(deep=ScanHost.Deep.NOT_YET)),
    )
    is_deep = scan.job_kind == Depth.DEEP
    part = len(scan.job_hosts) * scan.job_percent if is_deep else 0
    scope, now = Scope.load(), timezone.now()
    is_open = scope.is_open(now)
    return {
        "scan": scan,
        "machines": hosts["found"],
        "looked": hosts["found"] - hosts["left"],
        "deep_done": hosts["deep"],
        "deep_percent": (100 * hosts["deep"] + part) // (hosts["found"] or 1),
        "tried_percent": 100 * scan.tried // scan.size,
        "is_paused": scan.is_active and not is_open,
        "next_open": None if is_open else scope.next_open(now),
        "ahead": Scan.objects.filter(state__in=Scan.ACTIVE, pk__lt=scan.pk).exists(),
    }


@data_page
def scan_detail(request, pk):
    scan = get_object_or_404(Scan.objects.select_related("user"), pk=pk)
    page = Paginator(scan.hosts.select_related("device"), HOSTS_PER_PAGE).get_page(
        request.GET.get("trang")
    )
    weak = defaultdict(list)
    for finding in (
        Finding.objects.filter(source=Source.SCAN, place__in=[host.ip for host in page])
        .exclude(state__in=CLOSED)
        .by_level()
        .order_by("weight", "pk")
    ):
        weak[finding.place].append(finding)
    for host in page:
        host.weak = weak[host.ip] if host.found else []
    context = _progress(scan) | {"page": page, "query": query_without_page(request)}
    return render(request, "scans/detail.html", context)


@data_page
def live(request, pk):
    """Trang đang mở gọi lại mỗi 5 giây. Xong thì bảo trình duyệt tải lại cả trang."""
    scan = get_object_or_404(Scan.objects.select_related("user"), pk=pk)
    response = render(request, "scans/live.html", _progress(scan))
    if not scan.is_active:
        response["HX-Refresh"] = "true"
    return response


@require_POST
def scan_now(request, pk):
    row = get_object_or_404(ScanRange.objects.select_related("consent"), pk=pk)
    scope = Scope.load()
    problem = consent_problem(row, timezone.localdate())
    if not scope.settings.is_on:
        problem = "Bộ quét đang tắt"
    elif not problem and scope.next_open() is None:
        problem = "Chưa đặt khung giờ được quét"
    if problem:
        messages.error(request, f"Chưa quét được dải {row.network}. {problem}.")
        return redirect("quet")
    scan = enqueue(row, request.user)
    if scan is None:
        messages.warning(request, f"Dải {row.network} đang có lần quét chưa xong.")
        return redirect("quet")
    record(AuditEvent.Action.CREATE, f"Yêu cầu quét {row.network}", obj=scan)
    return redirect(scan)


@require_POST
def stop(request, pk):
    scan = get_object_or_404(Scan, pk=pk)
    waiting = (Scan.State.WAITING, Scan.State.RUNNING)
    if Scan.objects.filter(pk=pk, state__in=waiting).update(state=Scan.State.STOPPING):
        record(AuditEvent.Action.UPDATE, f"Yêu cầu dừng quét {scan.network}", obj=scan)
        messages.success(request, "Đang dừng, chậm nhất 15 giây là không gửi thêm gói tin nào")
    return redirect(scan)


@require_POST
def switch(request):
    """Tắt là dừng mọi lượt quét, không lượt nào bắt đầu tới khi bật lại."""
    setup = ScanSettings.load()
    setup.is_on = request.POST.get("bat") == "1"
    setup.save()
    said = "Đã bật bộ quét" if setup.is_on else "Đã tắt bộ quét, lượt đang chạy dừng trong 15 giây"
    record(AuditEvent.Action.UPDATE, said, obj=setup)
    messages.success(request, said)
    return redirect("quet")


# Kết nối Greenbone

# canh-bao thử ở nhịp 15 giây, mỗi lần thử lâu nhất 15 giây.
GIVE_UP = timedelta(seconds=60)


def _ask_check(row):
    Greenbone.objects.filter(pk=row.pk).update(asked_at=timezone.now())
    row.refresh_from_db()


@never_cache
@sensitive_post_parameters("password", "code")
@require_http_methods(["GET", "POST"])
def greenbone(request):
    """Nơi này nhận mật khẩu rồi sai Greenbone gửi gói tin nên lần nào lưu cũng hỏi mã MFA."""
    row = Greenbone.load()
    form = GreenboneForm(request.POST or None, instance=row)
    code = CodeForm(request.POST or None)
    if (
        request.method == "POST"
        and form.is_valid()
        and confirm_code(request, code, "Sai mã MFA khi sửa kết nối Greenbone")
    ):
        _ask_check(form.save())
        messages.success(request, "Đã lưu, đang thử kết nối")
        return redirect("greenbone")
    context = {"form": form, "code": code, "row": Greenbone.load()}
    return render(request, "scans/greenbone.html", context)


@data_page
def greenbone_state(request):
    return _greenbone_state(request, get_object_or_404(Greenbone))


@never_cache
@require_POST
def greenbone_check(request):
    row = get_object_or_404(Greenbone)
    _ask_check(row)
    return _greenbone_state(request, row)


def _greenbone_state(request, row):
    is_waiting = row.asked_at and row.asked_at > timezone.now() - GIVE_UP
    context = {"row": row, "is_waiting": is_waiting, "is_lost": row.asked_at and not is_waiting}
    return render(request, "scans/greenbone_state.html", context)


@require_POST
def greenbone_delete(request):
    row = get_object_or_404(Greenbone)
    row.delete()
    for scan_range in ScanRange.objects.filter(depth=Depth.DEEP):
        scan_range.depth = Depth.QUICK
        scan_range.save()
    messages.success(request, "Đã bỏ kết nối. Các dải đang đặt quét sâu chuyển về quét thường.")
    return redirect("greenbone")
