"""Trang Tổng quan, số liệu cho biểu đồ, tình trạng của một thiết bị."""

from functools import wraps

from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from alerts.thresholds import NEVER, Thresholds
from core.forms import NfcMixin
from core.middleware import quiet
from core.params import choice_param, id_param
from core.stats import stat
from diagram.health import Health
from inventory.models import Device, Site
from logs.store import StoreDown, TooWide

from . import charts, dashboards, ports, status
from .desk import Desk, age, missing
from .models import Dashboard, Monitor
from .prometheus import PrometheusDown, query
from .templatetags.so_lieu import khoang, phan_tram, so

MAX_PAGES = 10


def data_page(view):
    """Trang tự làm mới gọi các địa chỉ này nên không được kéo dài phiên đăng nhập."""
    return wraps(view)(never_cache(require_safe(quiet(view))))


def period_of(request):
    key = choice_param(request, "khoang", charts.PERIODS)
    return charts.PERIODS.get(key, charts.DAY)


@data_page
def chart_data(request, pk, key):
    device = get_object_or_404(Device, pk=pk)
    chart = charts.CHARTS.get(key)
    if not chart:
        raise Http404
    period = period_of(request)
    item = request.GET.get("muc", "")[:255]
    try:
        if chart.by and not item:
            item = charts.busiest_port(device.pk) if key == "port" else ""
            if not item:
                item = next(iter(charts.available(device.pk, period).get(key, [])), "")
        body = charts.read(device.pk, chart, period, item)
    except PrometheusDown:
        return JsonResponse({"problem": "Không đọc được số liệu"}, status=503)
    return JsonResponse(body | {"item": item})


def _now_stats(device, now):
    """Hàng ô ở trang thiết bị: còn kết nối không, có nặng tải không, chạy bao lâu rồi."""
    if now.online is None:
        return [stat(device.icon, "Kết nối", "Chưa có", "chờ khoảng 1 phút")]
    if now.online:
        text = (
            f"trả lời sau {so(now.latency)} ms" if now.latency is not None else "không trả lời ping"
        )
        found = [stat(device.icon, "Kết nối", "Đang nối", text, "ok")]
    else:
        text = "không trả lời đủ 90 giây"
        found = [stat(device.icon, "Kết nối", "Mất kết nối", text, "danger")]
    if now.availability is not None:
        text = "có kết nối trong 24 giờ"
        found.append(stat("history", "Ổn định", f"{phan_tram(now.availability)}%", text))
    limits = Thresholds()
    for key, name, icon in (("cpu", "CPU", "cpu"), ("ram", "RAM", "module")):
        if (value := getattr(now, key)) is not None:
            limit = limits.percent(key, device.pk)
            high = value >= limit
            text = "không cảnh báo thiết bị này" if limit == NEVER else f"ngưỡng {so(limit, 0)}%"
            found.append(stat(icon, name, f"{so(value, 0)}%", text, "warning" if high else "ok"))
    if now.clients is not None:
        found.append(stat("wifi", "Wi-Fi", so(now.clients, 0), "đang kết nối", unit="máy"))
    if now.uptime is not None:
        value, _, unit = khoang(now.uptime).partition(" ")
        text = f"phiên bản {now.version}" if now.version else "từ lần khởi động gần nhất"
        found.append(stat("clock", "Chạy liên tục", value, text, unit=unit))
    return found


@data_page
def device_now(request, pk):
    device = get_object_or_404(Device, pk=pk)
    context = {"device": device}
    try:
        context["now"] = now = status.of_device(device.pk)
        context["stats"] = _now_stats(device, now)
    except PrometheusDown:
        context["down"] = True
    return render(request, "monitor/device_now.html", context)


@never_cache
@require_safe
def port_list(request):
    """Các thiết bị có nhiều cổng mạng, thiết bị có cổng cần xem lên trước."""
    site = _site(request)
    devices = Device.objects.filter(kind__in=ports.KINDS, is_active=True).select_related("site")
    if site:
        devices = devices.filter(site=site)
    health = Health()
    context = {"site": site, "sites": Site.objects.filter(devices__in=devices).distinct()}
    try:
        boards = ports.boards([row.pk for row in devices if row.pk in health.watched])
    except PrometheusDown:
        boards, context["down"] = {}, True
    rows = [
        {"device": row, "state": health.of(row), "board": boards.get(row.pk)} for row in devices
    ]
    order = {"danger": 0, "warning": 1, "ok": 2}
    rows.sort(
        key=lambda row: (
            order.get(row["board"].level, 3) if row["board"] else 4,
            row["device"].kind != Device.Kind.SWITCH,
            row["device"].name.lower(),
        )
    )
    return render(request, "monitor/port_list.html", context | {"rows": rows})


def _port_context(device):
    health = Health()
    context = {"device": device, "state": health.of(device), "is_watched": False}
    if device.pk in health.watched:
        context["is_watched"] = True
        try:
            context["board"] = ports.boards([device.pk]).get(device.pk)
            context["load"] = status.loads([device.pk]).get(device.pk)
            warm = query(f'eve:temperature:celsius{{device="{device.pk}"}}')
            context["heat"] = max((row.value for row in warm), default=None)
        except PrometheusDown:
            context["down"] = True
    if not context.get("board"):
        context["declared"] = ports.declared(device)
    return context


@never_cache
@require_safe
def port_page(request, pk):
    device = get_object_or_404(Device.objects.select_related("site"), pk=pk)
    context = _port_context(device)
    context["others"] = Device.objects.filter(
        kind__in=ports.KINDS, is_active=True, site=device.site
    ).order_by("name")
    return render(request, "monitor/port_page.html", context)


@data_page
def port_now(request, pk):
    context = _port_context(get_object_or_404(Device, pk=pk))
    code = 503 if context.get("down") else 200
    return render(request, "monitor/port_now.html", context, status=code)


def device_context(request, monitor):
    """Phần giám sát của trang thiết bị."""
    if not monitor or not monitor.is_on or not monitor.device.is_active:
        return {}
    period = period_of(request)
    context = {"period": period, "periods": charts.PERIODS.values(), "cards": []}
    try:
        found = charts.available(monitor.device_id, period)
        port = charts.busiest_port(monitor.device_id) if "port" in found else ""
    except PrometheusDown:
        return context | {"down": True}
    for key, items in found.items():
        chart = charts.CHARTS[key]
        chosen = port if key == "port" and port in items else items[0]
        context["cards"].append({"chart": chart, "items": items, "item": chosen})
    return context


def _own(request, pk):
    return get_object_or_404(Dashboard, pk=pk, owner=request.user)


def _site(request):
    """Địa điểm đang lọc. Không chọn, chọn nơi đã xoá thì xem tất cả."""
    wanted = id_param(request, "dia-diem")
    return Site.objects.filter(pk=wanted).first() if wanted is not None else None


@never_cache
@require_safe
def overview(request, pk=None):
    pages = dashboards.of_user(request.user)
    page = next((item for item in pages if item.pk == pk), None) if pk else pages[0]
    if not page:
        raise Http404
    site = _site(request)
    widgets = dashboards.without(dashboards.shown(page), missing(request.user))
    context = {
        "pages": pages,
        "page": page,
        "widgets": dashboards.decorate(widgets, site),
        "can_add_page": len(pages) < MAX_PAGES,
        "site": site,
        "sites": Site.objects.filter(devices__monitor__is_on=True).distinct(),
        "periods": [charts.PERIODS[key] for key in ("24h", "7d", "90d")],
    }
    return render(request, "monitor/overview.html", context)


@data_page
def overview_tiles(request):
    """Hàng ô tóm tắt, kèm tuổi của số liệu để trang biết lúc nào là số cũ."""
    context = {"site": _site(request)}
    desk = Desk(request.user, context["site"])
    try:
        context |= {"tiles": desk.tiles(), "age": age()}
        status_code = 200
    except PrometheusDown:
        # Trang giữ nguyên các số đang hiện, chỉ đổi màu thành số cũ.
        context |= {"tiles": desk.blind_tiles(), "down": True}
        status_code = 503
    return render(request, "monitor/tiles.html", context, status=status_code)


@data_page
def widget(request, pk, number):
    """Nội dung một khối. Khối biểu đồ lấy số liệu qua chart_data."""
    item = dashboards.find(_own(request, pk), number)
    if not item or item["kind"] in (dashboards.DEVICE_CHART, dashboards.GATEWAY):
        raise Http404
    kind = item["kind"]
    if kind in missing(request.user):
        # Tài khoản không được xem phần này, hoặc phần này chưa khai báo gì.
        return render(request, "monitor/blocks/nothing.html")
    try:
        context = getattr(Desk(request.user, _site(request)), kind)()
    except PrometheusDown:
        return render(request, "monitor/blocks/down.html", status=503)
    except (StoreDown, TooWide):
        return render(request, "monitor/blocks/down.html", {"what": "nhật ký"}, status=503)
    return render(request, f"monitor/blocks/{kind}.html", context)


class PageForm(NfcMixin, forms.ModelForm):
    class Meta:
        model = Dashboard
        fields = ["name"]


class NewPageForm(PageForm):
    preset = forms.ChoiceField(
        label="Bố cục mẫu",
        choices=[
            ("", "Trang trống"),
            *((row.key, row.name) for row in dashboards.PRESETS.values()),
        ],
        required=False,
    )

    @property
    def presets(self):
        chosen = self["preset"].value() or ""
        return [(row, row.key == chosen) for row in dashboards.PRESETS.values()]


def _save_name(page, form):
    """Tên trùng với trang khác của cùng tài khoản thì báo ngay tại ô tên."""
    try:
        with transaction.atomic():
            page.save()
    except IntegrityError:
        form.add_error("name", "Đã có trang tên này")
        return False
    return True


@never_cache
@require_http_methods(["GET", "POST"])
def overview_new(request):
    if Dashboard.objects.filter(owner=request.user).count() >= MAX_PAGES:
        messages.warning(request, f"Mỗi tài khoản tối đa {MAX_PAGES} trang. Xoá bớt trang cũ.")
        return redirect("tong-quan")
    page = Dashboard(owner=request.user, position=MAX_PAGES)
    form = NewPageForm(request.POST or None, instance=page)
    if request.method == "POST" and form.is_valid():
        if preset := dashboards.PRESETS.get(form.cleaned_data["preset"]):
            page.widgets = dashboards.widgets_of(preset)
        if _save_name(page, form):
            if preset:
                messages.success(request, f"Đã tạo trang {page} theo mẫu {preset.name}")
                return redirect(page)
            messages.success(request, f"Đã tạo trang {page}. Thêm khối đầu tiên.")
            return redirect("tong-quan-them-o", page.pk)
    return render(request, "monitor/overview_new.html", {"form": form})


@never_cache
@require_http_methods(["GET", "POST"])
def overview_edit(request, pk):
    page = _own(request, pk)
    name = page.name
    form = PageForm(request.POST or None, instance=page)
    if request.method == "POST" and form.is_valid():
        if not dashboards.arrange(page, request.POST.get("bo-cuc", "")):
            # Trang được thêm, bớt ô ở cửa sổ khác trong lúc đang sửa.
            messages.error(request, "Chưa lưu được bố cục vì trang vừa thay đổi. Sửa lại từ đây.")
            return redirect("tong-quan-sua", page.pk)
        if _save_name(page, form):
            messages.success(request, "Đã lưu bố cục")
            return redirect(page)
    context = {
        "form": form,
        "page": page,
        "name": name,
        "widgets": dashboards.decorate(dashboards.shown(page)),
        "hidden": dashboards.decorate(dashboards.hidden(page)),
        "can_delete": Dashboard.objects.filter(owner=request.user).count() > 1,
    }
    return render(request, "monitor/overview_edit.html", context)


@require_POST
def overview_delete(request, pk):
    page = _own(request, pk)
    if Dashboard.objects.filter(owner=request.user).count() > 1:
        page.delete()
        messages.success(request, f"Đã xoá trang {page.name}")
    else:
        messages.warning(request, "Phải còn ít nhất một trang")
    return redirect("tong-quan")


class DeviceChoice(forms.ModelChoiceField):
    def label_from_instance(self, device):
        return f"{device.name}, {device.site.name}"


class WidgetForm(forms.Form):
    kind = forms.ChoiceField(
        label="Nội dung", choices=[(kind.key, kind.title) for kind in dashboards.KINDS.values()]
    )
    device = DeviceChoice(
        queryset=Device.objects.none(),
        label="Thiết bị",
        required=False,
        empty_label="Chọn thiết bị",
        help_text="Chỉ có thiết bị đang được giám sát.",
        error_messages={"invalid_choice": "Thiết bị này không còn được giám sát"},
    )
    chart = forms.CharField(required=False, max_length=300)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        watched = Monitor.objects.running().values("device")
        self.fields["device"].queryset = (
            Device.objects.filter(pk__in=watched).select_related("site").order_by("name")
        )

    @property
    def kinds(self):
        chosen = self["kind"].value()
        return [(kind, kind.key == chosen) for kind in dashboards.KINDS.values()]

    def clean(self):
        data = super().clean()
        if data.get("kind") != dashboards.DEVICE_CHART:
            return data
        if not data.get("device"):
            if "device" not in self.errors:
                self.add_error("device", "Chọn thiết bị")
            return data
        # Giá trị có dạng "port|ether1", biểu đồ chỉ có một mục thì là "cpu|".
        key, _, item = data.get("chart", "").partition("|")
        if key not in charts.CHARTS:
            self.add_error("chart", "Chọn biểu đồ")
        data["chart"], data["item"] = key, item
        return data


def _chart_choices(device):
    """Các biểu đồ có số liệu trong 7 ngày qua, xếp theo nhóm."""
    found = charts.available(device.pk, charts.PERIODS["7d"])
    groups = []
    for key, items in found.items():
        chart = charts.CHARTS[key]
        names = [
            (f"{key}|{item}", charts.readable(item) if chart.by else chart.title) for item in items
        ]
        groups.append((chart.title, names))
    return groups


@never_cache
@require_http_methods(["GET", "POST"])
def widget_new(request, pk):
    page = _own(request, pk)
    form = WidgetForm(request.POST or None, initial={"kind": "disks"})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if len(page.widgets) >= dashboards.MAX_WIDGETS:
            messages.warning(request, f"Mỗi trang tối đa {dashboards.MAX_WIDGETS} khối")
            return redirect(page)
        dashboards.add(page, data["kind"], data["device"], data["chart"], data.get("item", ""))
        page.save()
        messages.success(request, "Đã thêm vào cuối trang. Kéo tới chỗ muốn đặt rồi bấm Lưu.")
        return redirect("tong-quan-sua", page.pk)
    return render(request, "monitor/widget_new.html", {"form": form, "page": page})


@never_cache
@require_safe
def widget_charts(request):
    """Danh sách biểu đồ của thiết bị vừa chọn."""
    number = request.GET.get("device", "")
    device = Device.objects.filter(pk=number).first() if number.isdecimal() else None
    context = {"device": device}
    if device:
        try:
            context["groups"] = _chart_choices(device)
        except PrometheusDown:
            context["down"] = True
    return render(request, "monitor/widget_charts.html", context)
