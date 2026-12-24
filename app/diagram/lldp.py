"""Đọc bảng LLDP qua snmp_exporter: cổng nào đang cắm với thiết bị nào."""

import logging
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta

from django.db import models, transaction
from django.utils import timezone

from inventory.models import Device
from monitor.models import Monitor
from monitor.snmp import snmp_url
from monitor.trial import SNMP_WAIT, NotReady, fetch

from .models import Link, LldpRead, Neighbour, port_key

log = logging.getLogger("eve.diagram")

MODULE = "lldp"
EVERY = timedelta(days=1)
RETRY = timedelta(hours=6)
# Thiết bị không còn thấy bên cạnh quá lâu thì bỏ gợi ý.
FORGET = timedelta(days=30)
LINE = re.compile(r"^(lldp\w+)\{(.*)\} \S+$", re.MULTILINE)
INDEX = ("lldpRemTimeMark", "lldpRemLocalPortNum", "lldpRemIndex")
LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')
ESCAPES = {"\\n": " ", '\\"': '"', "\\\\": "\\"}


@dataclass(frozen=True)
class Seen:
    port: str
    name: str
    other_port: str
    address: str | None


def _plain(text):
    """Thiết bị ghi địa chỉ MAC dạng nhị phân thì chữ đọc ra toàn ký tự lạ, coi như không có."""
    text = re.sub(r'\\n|\\"|\\\\', lambda found: ESCAPES[found[0]], text).replace("\0", "").strip()
    return text if text.isprintable() and "\ufffd" not in text else ""


def parse(body):
    """Các thiết bị bên cạnh trong câu trả lời của snmp_exporter."""
    local, remote, addresses = defaultdict(dict), defaultdict(dict), {}
    for name, text in LINE.findall(body):
        labels = {key: _plain(value) for key, value in LABEL.findall(text)}
        if name == "lldpRemManAddrIfSubtype":
            key = tuple(labels.get(part, "") for part in INDEX)
            addresses.setdefault(key, labels.get("lldpRemManAddr", ""))
        elif name.startswith("lldpRem"):
            remote[tuple(labels.get(part, "") for part in INDEX)][name] = labels.get(name, "")
        else:
            local[labels.get("lldpLocPortNum", "")][name] = labels.get(name, "")
    rows = {}
    for key, found in remote.items():
        here = local[key[1]]
        port = here.get("lldpLocPortId") or here.get("lldpLocPortDesc") or key[1]
        # PortId của máy tính, điện thoại thường là địa chỉ MAC, khi đó tên cổng nằm ở mô tả.
        other = found.get("lldpRemPortId") or found.get("lldpRemPortDesc") or ""
        if re.fullmatch(r"(?:[0-9A-Fa-f]{2}[:-]?){6}", other):
            other = found.get("lldpRemPortDesc") or other
        address = _address(addresses.get(key, ""))
        name = found.get("lldpRemSysName", "")
        if name or address:
            seen = Seen(port[:100], name[:255], other[:100], address)
            rows[seen.port, seen.name, seen.other_port] = seen
    return list(rows.values())


def _address(text):
    try:
        return models.GenericIPAddressField().clean(text, None) if text else None
    except Exception:
        return None


def ask(monitor):
    """Hỏi một thiết bị. Trả về (danh sách, lý do lỗi)."""
    url = snmp_url(monitor.device.mgmt_ip, monitor.account, (MODULE,))
    status, body = fetch(url, SNMP_WAIT)
    if status != 200:
        return [], "Thiết bị không trả lời SNMP"
    return parse(body), ""


def save(device, rows, problem, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        LldpRead.objects.update_or_create(device=device, defaults={"at": now, "problem": problem})
        for row in rows:
            Neighbour.objects.update_or_create(
                device=device,
                port=row.port,
                name=row.name,
                other_port=row.other_port,
                defaults={"address": row.address, "seen_at": now},
            )
        if not problem:
            # Dây đã rút thì gợi ý chưa dùng tới cũng bỏ. Gợi ý đã bấm Bỏ qua thì giữ thêm một thời
            # gian, tránh việc thiết bị khởi động lại rồi hiện lại từ đầu.
            gone = Neighbour.objects.filter(device=device, seen_at__lt=now)
            gone.filter(models.Q(is_ignored=False) | models.Q(seen_at__lt=now - FORGET)).delete()


def readable():
    return (
        Monitor.objects.running()
        .filter(account__isnull=False)
        .exclude(device__kind__in=(Device.Kind.VM, Device.Kind.UPS))
        .select_related("device", "account")
    )


def read_site(site):
    """Nút Đọc LLDP. Trả về (số thiết bị đọc được, số thiết bị lỗi)."""
    monitors = list(readable().filter(device__site=site))
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(ask, monitors))
    for monitor, (rows, problem) in zip(monitors, answers, strict=True):
        save(monitor.device, rows, problem)
    failed = sum(bool(problem) for _, problem in answers)
    return len(monitors) - failed, failed


def refresh_next(now=None):
    """Mỗi lượt của canh-bao đọc tối đa một thiết bị, một ngày một lần."""
    now = now or timezone.now()
    old = models.Q(device__lldp_read=None) | models.Q(device__lldp_read__at__lte=now - EVERY)
    old |= models.Q(device__lldp_read__at__lte=now - RETRY) & ~models.Q(
        device__lldp_read__problem=""
    )
    first = models.F("device__lldp_read__at").asc(nulls_first=True)
    monitor = readable().filter(old).order_by(first, "device_id").first()
    if monitor:
        try:
            save(monitor.device, *ask(monitor), now=now)
        except NotReady:
            log.warning("snmp_exporter chưa trả lời, lượt sau đọc LLDP lại")
    return monitor


@dataclass
class Hint:
    """Một gợi ý đã tìm ra thiết bị bên kia. clash: đường nối đang khai khác với LLDP."""

    row: Neighbour
    other: Device
    clash: Link | None


def hints(site):
    """(gợi ý chưa có trên sơ đồ, thiết bị LLDP thấy mà danh mục chưa có)."""
    rows = list(
        Neighbour.objects.filter(device__site=site, device__is_active=True, is_ignored=False)
        .select_related("device")
        .order_by("device__name", "port")
    )
    if not rows:
        return [], []
    devices = list(
        Device.objects.filter(is_active=True, parent=None)
        .exclude(kind=Device.Kind.VM)
        .select_related("site")
    )
    by_ip = {(device.site_id, device.mgmt_ip): device for device in devices if device.mgmt_ip}
    by_name = defaultdict(list)
    for device in devices:
        by_name[device.name.lower().split(".")[0]].append(device)
    links = list(Link.objects.shown().select_related("a", "b"))
    ends = {}
    for link in links:
        for device_id, port in ((link.a_id, link.a_port), (link.b_id, link.b_port)):
            if port:
                ends[device_id, port_key(port)] = link
    pairs = {
        frozenset((link.a_id, link.b_id)) for link in links if not (link.a_port or link.b_port)
    }
    known, strange, told = [], [], set()
    for row in rows:
        # SW-TRUSO-01.congty.local vẫn là SW-TRUSO-01.
        named = by_name.get(row.name.lower().split(".")[0], []) if row.name else []
        # Trùng tên ở nơi khác thì ưu tiên thiết bị cùng địa điểm.
        named.sort(key=lambda device: device.site_id != site.pk)
        other = by_ip.get((row.device.site_id, row.address)) or (named[0] if named else None)
        if other is None:
            strange.append(row)
            continue
        if other == row.device:
            continue
        link = ends.get((row.device_id, port_key(row.port)))
        if link and other.pk in (link.a_id, link.b_id) or {row.device_id, other.pk} in pairs:
            continue
        # Hai đầu cùng báo một sợi dây thì chỉ hỏi một lần.
        mark = frozenset(
            ((row.device_id, port_key(row.port)), (other.pk, port_key(row.other_port)))
        )
        if mark in told:
            continue
        told.add(mark)
        known.append(Hint(row, other, link))
    return known, strange


def accept(row, other):
    """Đưa gợi ý thành đường nối. Cổng này đang khai nối với chỗ khác thì sửa đường nối đó."""
    key = port_key(row.port)
    for link in Link.objects.of_device(row.device).select_for_update():
        port, now_other, _ = link.other(row.device_id)
        if port and port_key(port) == key:
            if now_other == other:
                return link
            break
    else:
        link = Link()
    link.a, link.a_port = row.device, row.port[:60]
    link.b, link.b_port = other, row.other_port[:60]
    link.source, link.needs_check = Link.Source.LLDP, False
    link.confirmed_at = timezone.now()
    link.save()
    return link
