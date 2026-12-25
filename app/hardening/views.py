from datetime import timedelta

from django.contrib import messages
from django.db.models import OuterRef, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from audit.log import record
from audit.models import AuditEvent
from configs import runner
from configs.models import ConfigRun
from connect.forms import guess_platform
from connect.models import DeviceAccount
from inventory.models import Device
from monitor.pages import data_page
from security.models import CLOSED, Finding, Level

from .check import key_of, save
from .models import Check, State
from .rules import BOOK
from .rules.nas import LIMIT, MANUAL, maker

Kind = Device.Kind
KINDS = (
    Kind.FIREWALL,
    Kind.ROUTER,
    Kind.SWITCH,
    Kind.WIFI,
    Kind.SERVER,
    Kind.VM,
    Kind.STORAGE,
)
# Cấu hình đọc mỗi đêm nên quá 3 ngày là có trục trặc. NAS thì người xem lại mỗi nửa năm.
OLD, OLD_NAS = timedelta(days=3), timedelta(days=180)
SECTIONS = [
    (State.BAD, "Chưa đạt"),
    (State.UNKNOWN, "Chưa kết luận được"),
    (State.GOOD, "Không thấy các vấn đề này"),
    (State.NOT_USED, "Không áp dụng cho thiết bị này"),
]
ANSWERS = [
    (State.GOOD, "Đã ổn"),
    (State.BAD, "Đang bị"),
    (State.UNKNOWN, "Chưa xem"),
    (State.NOT_USED, "Không áp dụng"),
]


def _is_old(check):
    limit = OLD_NAS if check.platform in MANUAL else OLD
    return check.checked_at < timezone.now() - limit


def _missing(device, account):
    """Vì sao chưa có kết quả."""
    if maker(device):
        return "NAS cần người trả lời bảng tự kiểm tra"
    if account is None:
        return "Chưa có tài khoản Backup hoặc Đọc cấu hình"
    if not account.platform:
        return "Tài khoản đó chưa chọn loại thiết bị"
    if not device.mgmt_ip:
        return "Chưa ghi IP quản trị"
    return device.last_error or "Đang chờ lần đọc đầu tiên, lúc 02:10 đêm nay"


@data_page
def check_list(request):
    last = ConfigRun.objects.filter(
        device=OuterRef("pk"), what=ConfigRun.What.CONFIG, done_at__isnull=False
    )
    devices = (
        Device.objects.filter(is_active=True, kind__in=KINDS)
        .select_related("site", "config_check")
        .annotate(last_error=Subquery(last.values("error")[:1]))
        .order_by("name")
    )
    # Có cả hai loại thì xét tài khoản Backup, giống bộ đọc cấu hình.
    readers = DeviceAccount.objects.filter(purpose__in=DeviceAccount.AUTOMATIC)
    accounts = {account.device_id: account for account in readers.order_by("-purpose")}
    checks, missing = [], []
    for device in devices:
        if (check := getattr(device, "config_check", None)) is None:
            missing.append((device, _missing(device, accounts.get(device.pk))))
            continue
        checks.append(
            {
                "device": device,
                "check": check,
                "bad": check.count(State.BAD),
                "unknown": check.count(State.UNKNOWN),
                "good": check.count(State.GOOD),
                "is_old": _is_old(check),
                "error": "" if check.user_id else device.last_error,
            }
        )
    checks.sort(key=lambda row: -row["bad"])
    return render(request, "hardening/list.html", {"checks": checks, "missing": missing})


def _rules(device, check):
    """(các quy tắc, điều không xem được, có phải người trả lời tay)."""
    if vendor := maker(device):
        return MANUAL[vendor], LIMIT, True
    if platform := check.platform if check else guess_platform(device):
        if platform in BOOK:
            return *BOOK[platform][1:], False
    return [], "", False


@data_page
def check_detail(request, device_pk):
    device = get_object_or_404(Device.objects.select_related("site"), pk=device_pk)
    request.access.at(device.site_id)
    check = Check.objects.select_related("user").filter(device=device).first()
    rules, limit, is_manual = _rules(device, check)
    if not check and not is_manual:
        account = device.accounts.filter(purpose__in=DeviceAccount.AUTOMATIC).first()
        run = device.config_runs.filter(what=ConfigRun.What.CONFIG, done_at__isnull=False).first()
        device.last_error = run.error if run else ""
        reason = _missing(device, account)
    else:
        reason = ""
    results = check.results if check else {}
    findings = {
        finding.key: finding
        for finding in Finding.objects.filter(
            key__in=[key_of(device.pk, rule.code) for rule in rules]
        ).exclude(state__in=CLOSED)
    }
    rows = [
        {
            "rule": rule,
            "state": results[rule.code]["state"],
            "notes": results[rule.code]["notes"],
            "finding": findings.get(key_of(device.pk, rule.code)),
        }
        for rule in rules
        if rule.code in results
    ]
    rows.sort(key=lambda row: Level.values.index(row["rule"].level))
    context = {
        "device": device,
        "check": check,
        "is_old": check and _is_old(check),
        "sections": [
            (state, title, found)
            for state, title in SECTIONS
            if (found := [row for row in rows if row["state"] == state])
        ],
        "limit": limit,
        "reason": reason,
        "questions": [
            (rule, results.get(rule.code, {}).get("state", State.UNKNOWN)) for rule in rules
        ]
        if is_manual and device.is_active
        else [],
        "answers": ANSWERS,
        "can_read": device.is_active and runner.accounts().filter(device=device).exists(),
    }
    return render(request, "hardening/detail.html", context)


@require_POST
def answer(request, device_pk):
    """Lưu bảng tự kiểm tra của NAS."""
    device = get_object_or_404(Device, pk=device_pk, is_active=True)
    if not (vendor := maker(device)):
        raise Http404
    now, results = timezone.now(), {}
    for rule in MANUAL[vendor]:
        state = request.POST.get(rule.code)
        if state not in State.values:
            state = State.UNKNOWN
        notes = [f"Tự kiểm tra ngày {timezone.localtime(now):%d/%m/%Y}, người xem: {request.user}"]
        results[rule.code] = {"state": state, "notes": notes if state == State.BAD else []}
    save(device, vendor, MANUAL[vendor], results, user=request.user, now=now)
    bad = sum(row["state"] == State.BAD for row in results.values())
    record(
        AuditEvent.Action.UPDATE,
        f"Tự kiểm tra bảo mật {device}: {bad} mục chưa đạt trên {len(results)}",
        obj=device,
    )
    messages.success(request, f"Đã lưu. {bad} mục chưa đạt." if bad else "Đã lưu.")
    return redirect("kiem-cau-hinh", device.pk)
