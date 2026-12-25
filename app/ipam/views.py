from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.roles import super_admin_only
from audit.log import record
from audit.models import AuditEvent
from brain.index import together
from configs import runner
from configs.models import ConfigRun
from core.params import id_param, text_param
from core.sheets import FileProblem
from core.stats import stat
from inventory.forms import UploadForm
from inventory.models import ImportDraft, Site

from . import arp, excel, rules
from .forms import AddressForm, SubnetForm, VlanForm
from .models import ArpSeen, IpAddress, Subnet, Vlan

PER_PAGE = 100
ADVICE = 50
DRAFT = ImportDraft.Kind.IP


def _back(subnet):
    return redirect(f"{reverse('ip')}?dai={subnet.pk}")


def _panel(request, subnet, rows):
    """Phần bên phải: các ô địa chỉ của dải đang chọn."""
    blocks = subnet.network.num_addresses // 256
    block = id_param(request, "khoi") or 0
    block = min(block, max(blocks - 1, 0))
    drawn = subnet.network.version == 4 and subnet.countable
    names = []
    if drawn and blocks > 1:
        names = [(i, f"{subnet.network.network_address + i * 256} trở đi") for i in range(blocks)]
    return {
        "cells": rules.picture(subnet, rows, block) if drawn else [],
        "blocks": names,
        "block": block,
        "next_free": rules.next_free(subnet, {row.address for row in rows}),
    }


def _stats(site, subnets, clashes, advice):
    counted = [item.usage for item in subnets if item.usage["total"]]
    used, size = sum(row["used"] for row in counted), sum(row["total"] for row in counted)
    tight = sum(bool(row["level"]) for row in counted)
    full = any(row["level"] == "danger" for row in counted)
    vlans = Vlan.objects.filter(site=site).count()
    found = [
        stat("ip", "Dải IP", len(subnets), f"{vlans} VLAN ở {site.name}", url=reverse("vlan")),
        stat(
            "device",
            "IP đã dùng",
            used,
            f"{used * 100 // size}% của các dải" if size else "",
            unit=f"/ {size}",
        ),
        stat(
            "warn",
            "Dải gần hết IP",
            tight,
            "còn dưới 15%" if tight else "dải nào cũng còn chỗ",
            "danger" if full else "warning" if tight else "ok",
        ),
        stat(
            "bad",
            "Trùng IP",
            clashes,
            "sửa một trong hai thiết bị" if clashes else "không có",
            "danger" if clashes else "ok",
        ),
    ]
    if advice:
        found.append(stat("search", "Khuyến nghị", advice, "xem So với bảng ARP", "warning"))
    elif advice == 0:
        found.append(stat("search", "Khuyến nghị", 0, "khớp với bảng ARP", "ok"))
    return found


def _advice_count(context):
    """None khi chưa đọc được bảng ARP nào, lúc đó chưa nói được là khớp hay không."""
    return context["advice_total"] if context.get("arp_covers") else None


def _arp(site, subnets):
    """Khuyến nghị sau khi so với bảng ARP của các thiết bị ở địa điểm này."""
    found = arp.advice(site, subnets)
    readers = runner.accounts().filter(device__site=site, reads_arp=True)
    last = ConfigRun.objects.filter(
        device__site=site, what=ConfigRun.What.ARP, done_at__isnull=False
    ).select_related("device")
    return {
        "advice": found[:ADVICE],
        "advice_total": len(found),
        "arp_covers": arp.covers(site, subnets),
        "arp_readers": [account.device for account in readers],
        "arp_last": last.first(),
    }


@never_cache
@require_safe
def ip_home(request):
    sites = list(Site.objects.annotate(count=Count("subnets")).order_by("name"))
    chosen = Subnet.objects.select_related("site", "vlan").filter(pk=id_param(request, "dai"))
    subnet = chosen.first()
    site_id = subnet.site_id if subnet else id_param(request, "dia-diem")
    site = next((s for s in sites if s.pk == site_id), None)
    site = site or next((s for s in sites if s.count), sites[0] if sites else None)
    subnets = list(Subnet.objects.filter(site=site).select_related("vlan", "site"))
    taken = {}
    for subnet_id, address in IpAddress.objects.filter(subnet__site=site).values_list(
        "subnet_id", "address"
    ):
        taken.setdefault(subnet_id, set()).add(address)
    for item in subnets:
        item.usage = rules.usage(item, taken.get(item.pk, set()))
    current = next((s for s in subnets if subnet and s.pk == subnet.pk), None)
    current = current or (subnets[0] if subnets else None)
    context = {
        "sites": sites,
        "site": site,
        "subnets": subnets,
        "current": current,
        "clashes": rules.clashes(site) if site else [],
    }
    if site and request.user.is_superuser:
        context |= _arp(site, subnets)
    if subnets:
        context["stats"] = _stats(site, subnets, len(context["clashes"]), _advice_count(context))
    if current:
        rows = list(current.addresses.select_related("device"))
        text = text_param(request, "tim")
        shown = current.addresses.select_related("device").search(text) if text else rows
        page = Paginator(shown, PER_PAGE).get_page(request.GET.get("trang"))
        query = urlencode({"dai": current.pk, "tim": text})
        context |= _panel(request, current, rows) | {"page": page, "query": query, "text": text}
        context["row_count"] = len(rows)
    return render(request, "ipam/home.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def subnet_edit(request, pk=None):
    subnet = get_object_or_404(Subnet, pk=pk) if pk else None
    if subnet is None and not Site.objects.exists():
        messages.warning(request, "Thêm địa điểm trước, sau đó mới thêm được dải IP.")
        return redirect("dia-diem-them")
    initial = {} if subnet else {"site": id_param(request, "dia-diem")}
    form = SubnetForm(request.POST or None, instance=subnet, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("network", "Dải này vừa bị chồng lên một dải khác")
        else:
            messages.success(request, f"Đã lưu dải {saved}")
            return _back(saved)
    return render(request, "ipam/subnet_form.html", {"form": form, "subnet": subnet})


@require_POST
def subnet_delete(request, pk):
    subnet = get_object_or_404(Subnet, pk=pk)
    with transaction.atomic():
        if subnet.addresses.filter(is_mgmt=False).exists():
            messages.error(request, f"Dải {subnet} còn IP đã ghi. Thu hồi hết rồi mới xoá được.")
            return _back(subnet)
        subnet.addresses.all().delete()
        subnet.delete()
    messages.success(request, f"Đã xoá dải {subnet}")
    return redirect(f"{reverse('ip')}?dia-diem={subnet.site_id}")


@never_cache
@require_http_methods(["GET", "POST"])
def address_edit(request, pk=None, subnet_pk=None):
    if pk:
        row = get_object_or_404(IpAddress.objects.select_related("subnet", "device"), pk=pk)
        subnet = row.subnet
        if row.is_mgmt:
            messages.info(request, f"{row} là IP quản trị của {row.device}, sửa ở trang này.")
            return redirect("thiet-bi-sua", row.device_id)
    else:
        row, subnet = None, get_object_or_404(Subnet, pk=subnet_pk)
    form = AddressForm(
        request.POST or None,
        instance=row,
        subnet=subnet,
        initial={} if row else {"address": text_param(request, "ip")},
    )
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("address", "IP này vừa có người khác ghi")
        else:
            messages.success(request, f"Đã lưu {saved}")
            return _back(subnet)
    return render(request, "ipam/address_form.html", {"form": form, "row": row, "subnet": subnet})


@require_POST
def address_delete(request, pk):
    row = get_object_or_404(IpAddress.objects.select_related("subnet"), pk=pk, is_mgmt=False)
    row.delete()
    messages.success(request, f"Đã thu hồi {row}, IP này trống trở lại")
    return _back(row.subnet)


@never_cache
@require_safe
def vlan_list(request):
    vlans = Vlan.objects.select_related("site").prefetch_related("subnets")
    return render(request, "ipam/vlan_list.html", {"vlans": vlans})


@never_cache
@require_http_methods(["GET", "POST"])
def vlan_edit(request, pk=None):
    vlan = get_object_or_404(Vlan, pk=pk) if pk else None
    form = VlanForm(request.POST or None, instance=vlan)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("number", "Địa điểm này đã có VLAN cùng số")
        else:
            messages.success(request, f"Đã lưu {saved}")
            return redirect("vlan")
    return render(request, "ipam/vlan_form.html", {"form": form, "vlan": vlan})


@require_POST
def vlan_delete(request, pk):
    vlan = get_object_or_404(Vlan, pk=pk)
    try:
        vlan.delete()
    except ProtectedError:
        messages.error(request, f"{vlan} còn dải IP, xoá hoặc sửa dải IP trước")
    else:
        messages.success(request, f"Đã xoá {vlan}")
    return redirect("vlan")


@require_POST
def export(request):
    rows = list(
        IpAddress.objects.select_related("subnet__site", "device").order_by(
            "subnet__site__name", "address"
        )
    )
    record(AuditEvent.Action.EXPORT, f"Danh sách IP, Excel, {len(rows)} dòng")
    file = excel.export_file(rows, Subnet.objects.select_related("site", "vlan"))
    name = f"danh-sach-ip-{timezone.localdate():%Y-%m-%d}.xlsx"
    return FileResponse(file, as_attachment=True, filename=name)


@never_cache
@require_http_methods(["GET", "POST"])
def import_upload(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        file = form.cleaned_data["file"]
        try:
            rows = excel.read(file)
        except FileProblem as problem:
            form.add_error("file", str(problem))
        else:
            draft = ImportDraft.start(request.user, DRAFT, file.name, rows)
            return redirect("ip-nhap-xem", draft.pk)
    return render(
        request,
        "ipam/import_upload.html",
        {"form": form, "has_subnet": Subnet.objects.exists()},
    )


@never_cache
@require_safe
def import_template(request):
    return FileResponse(excel.template_file(), as_attachment=True, filename="mau-danh-sach-ip.xlsx")


@never_cache
@require_safe
def import_preview(request, pk):
    draft = ImportDraft.objects.filter(pk=pk, user=request.user, kind=DRAFT).first()
    if draft is None:
        messages.warning(request, "Bản xem trước không còn. Chọn lại file.")
        return redirect("ip-nhap")
    update = request.GET.get("cap-nhat") == "1"
    rows = excel.check(draft.rows, update)
    good = [r for r in rows if not r.errors]
    return render(
        request,
        "ipam/import_preview.html",
        {
            "draft": draft,
            "update": update,
            "good": good,
            "good_new": sum(not r.updates for r in good),
            "good_update": sum(r.updates for r in good),
            "bad": [r for r in rows if r.errors],
        },
    )


@never_cache
@require_safe
def import_errors(request, pk):
    draft = get_object_or_404(ImportDraft, pk=pk, user=request.user, kind=DRAFT)
    rows = excel.check(draft.rows, request.GET.get("cap-nhat") == "1")
    name = f"dong-loi-{timezone.localdate():%Y-%m-%d}.xlsx"
    return FileResponse(excel.errors_file(rows), as_attachment=True, filename=name)


@require_POST
def import_confirm(request, pk):
    try:
        with transaction.atomic():
            drafts = ImportDraft.objects.select_for_update()
            draft = drafts.filter(pk=pk, user=request.user, kind=DRAFT).first()
            if draft is None:
                messages.warning(request, "File này đã nhập rồi hoặc đã hết hạn.")
                return redirect("ip")
            rows = excel.check(draft.rows, request.POST.get("cap-nhat") == "1")
            good = [r for r in rows if not r.errors]
            with together():
                for row in good:
                    row.form.save()
            if good:
                record(
                    AuditEvent.Action.IMPORT,
                    f"IP từ Excel {draft.file_name[:120]}: {len(good)} dòng, "
                    f"bỏ {len(rows) - len(good)} dòng lỗi",
                )
                draft.delete()
    except IntegrityError:
        messages.error(request, "Danh sách IP vừa thay đổi. Xem trước lại rồi nhập.")
        return redirect("ip-nhap-xem", pk)
    if not good:
        messages.error(request, "Chưa có dòng nào đúng để nhập")
        return redirect("ip-nhap-xem", pk)
    messages.success(request, f"Đã nhập {len(good)} IP")
    return redirect("ip")


@require_POST
@super_admin_only
def arp_read(request, site_pk):
    """Nút So lại ngay: nhờ doc-cau-hinh đọc bảng ARP của địa điểm này."""
    site = get_object_or_404(Site, pk=site_pk)
    readers = runner.accounts().filter(device__site=site, reads_arp=True)
    asked = [
        runner.ask(account.device, ConfigRun.Why.HAND, what=ConfigRun.What.ARP, user=request.user)
        for account in readers
    ]
    if not asked:
        return render(request, "configs/run.html", {"run": None})
    return render(request, "configs/run.html", {"run": asked[-1]})


def _arp_done(request, pk, summary, **values):
    row = get_object_or_404(ArpSeen.objects.select_related("site"), pk=pk)
    with transaction.atomic():
        ArpSeen.objects.filter(pk=pk).update(**values)
        record(AuditEvent.Action.UPDATE, summary.format(row), obj=row.site)
    messages.success(request, summary.format(row))
    return redirect(f"{reverse('ip')}?dia-diem={row.site_id}")


@require_POST
@super_admin_only
def arp_ignore(request, pk):
    return _arp_done(request, pk, "Bỏ qua IP lạ {}", is_ignored=True)


@require_POST
@super_admin_only
def arp_checked(request, pk):
    """Đã biết vì sao đổi MAC, ví dụ vừa thay máy. Lần đổi sau vẫn báo."""
    return _arp_done(request, pk, "Đã kiểm tra IP {} đổi MAC", mac_changed_at=None)
