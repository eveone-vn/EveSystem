from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from accounts.roles import can_open
from audit.log import record
from audit.models import AuditEvent
from core.stats import stat
from monitor.charts import PERIODS
from monitor.pages import data_page, period_of
from monitor.prometheus import PrometheusDown
from monitor.templatetags.so_lieu import so

from . import quality, runner
from .forms import NetSettingsForm
from .models import NetSettings, SpeedTest, latest, wait_left

SHOWN = 14


def speed_stat(test, setup, url=""):
    """Ô Speed test, dùng chung cho trang Internet, màn hình giám sát."""
    if test is None:
        text = "Đo theo lịch hoặc bấm Chạy ngay"
        return stat("speed", "Speed test", "Chưa đo", text, url=url)
    at = f"{timezone.localtime(test.ended_at or test.created_at):%H:%M %d/%m}"
    percent = quality.percent_of_plan(test, setup)
    level, text = "ok", f"Tải lên {so(test.up, 0)} Mbps, {at}"
    if percent is not None:
        # Dưới 7 phần 10 gói cước là chênh nhiều hơn sai số của phép đo.
        level = "ok" if percent >= 70 else "warning"
        text = f"Đạt {so(percent, 0)}% gói cước, {at}"
    return stat("speed", "Speed test", so(test.down, 0), text, level, url, unit="Mbps")


def _stats(setup, target):
    if target is None:
        found = [stat("internet", "Internet", "Chưa có", "Chờ khoảng 1 phút")]
    else:
        ms = so(target.ms, 0) if target.ms is not None else "0"
        jitter = so(target.jitter) if target.jitter is not None else "0"
        said = quality.said(target)
        loss_level = "ok" if target.loss < quality.LOSS_WARNING else target.level
        found = [
            stat("internet", "Trả lời", ms, said, target.level, unit="ms"),
            stat("warn", "Mất gói", so(target.loss), "trong 5 phút qua", loss_level, unit="%"),
            stat(
                "overview",
                "Dao động",
                jitter,
                "nên dưới 30 ms để gọi điện, họp",
                "warning" if (target.jitter or 0) >= quality.JITTER_MS else "ok",
                unit="ms",
            ),
        ]
    return [*found, speed_stat(latest(), setup)]


def _speed(request, setup):
    now = timezone.now()
    tests = list(SpeedTest.objects.select_related("by")[:SHOWN])
    left = wait_left(now)
    return {
        "setup": setup,
        "tests": tests,
        "busy": next((row for row in tests if row.is_busy), None),
        "minutes": -(-int(left.total_seconds()) // 60) if left else 0,
    }


@never_cache
@require_http_methods(["GET", "POST"])
def page(request):
    setup = NetSettings.load()
    form = None
    if can_open(request.user, reverse("internet-do-ngay")):
        form = NetSettingsForm(request.POST or None, instance=setup)
        if request.method == "POST" and form.is_valid():
            form.save()
            messages.success(request, "Đã lưu cách đo Internet, áp dụng sau khoảng 15 giây.")
            return redirect("internet")
    period = period_of(request)
    context = {
        "form": form,
        "period": period,
        "periods": PERIODS.values(),
        "charts": [
            {
                "key": key,
                "title": title,
                "url": reverse("internet-bieu-do", args=[key], query={"khoang": period.key}),
            }
            for key, (title, _, _) in quality.CHARTS.items()
        ],
    }
    return render(request, "internet/page.html", context | _speed(request, setup))


@data_page
def now(request):
    setup = NetSettings.load()
    try:
        rows = quality.targets(setup)
        context = {"targets": rows, "lines": quality.lines()}
        context["flows"], context["days_left"] = quality.flow_table()
        context["stats"] = _stats(setup, quality.best(rows))
    except PrometheusDown:
        return render(request, "internet/now.html", {"down": True}, status=503)
    return render(request, "internet/now.html", context)


@data_page
def chart(request, key):
    if key not in quality.CHARTS:
        raise Http404
    try:
        return JsonResponse(quality.chart(key, period_of(request)))
    except PrometheusDown:
        return JsonResponse({"problem": "Không đọc được số liệu"}, status=503)


@data_page
def speed(request):
    """Phần Speed test, tự hỏi lại trong lúc đang đo."""
    return render(request, "internet/speed.html", _speed(request, NetSettings.load()))


@require_POST
def run_now(request):
    test = runner.add(timezone.now(), request.user)
    if test:
        record(AuditEvent.Action.CREATE, "Chạy speed test", obj=test)
        messages.success(request, "Đang đo, khoảng 1 phút. Internet của công ty sẽ chậm lúc này.")
    else:
        messages.warning(request, "Hai lượt đo phải cách nhau ít nhất 10 phút.")
    return redirect(reverse("internet") + "#speed-test")
