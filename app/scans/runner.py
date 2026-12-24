"""Đưa các lần quét đi từng bước. canh-bao gọi tick() mỗi 15 giây.

Bộ quét chỉ biết gửi gói tin tới danh sách IP được giao. Quyết định quét gì, lúc nào nằm ở đây.
Phạm vi được hỏi lại trước mỗi lượt giao việc, trong lúc lượt đang chạy: rút văn bản đồng ý, thêm
IP loại trừ, hết khung giờ hay tắt công tắc thì lượt đang chạy dừng trong vòng 15 giây.
"""

import ipaddress
import logging
import secrets
from collections import defaultdict
from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from audit.log import record
from audit.models import AuditEvent
from inventory.models import Device
from security.findings import Seen, report
from security.models import Depth, Finding, Level, Repeat, Source
from security.models import State as FindingState
from security.scope import Scope, consent_problem

from . import client, deep, rules
from .models import BLOCK, Greenbone, Scan, ScanHost

log = logging.getLogger("eve.scans")
State, HostState, Deep = Scan.State, ScanHost.State, ScanHost.Deep
MOST_HOSTS = 4
MOST_TRIES = 3
# Greenbone cần thời gian để dừng hẳn. Hỏi lại từng nhịp, khoảng 5 phút.
MOST_WAITS = 20
# Bộ quét nối tới Greenbone, đăng nhập rồi hỏi hai câu.
CHECK_WAIT = 15
# Đủ để chạy tiếp ở lần mở khung giờ tuần sau, quá nữa thì kết quả đầu đã cũ.
LONGEST = timedelta(days=8)
# Khung giờ qua đêm vắt sang tháng mới, tuần mới vẫn là lần mở cửa cũ.
APART = timedelta(days=6)
SHOWN_IPS = 100
LOOKED = (HostState.DONE, HostState.PARTIAL, HostState.SILENT)
DOWN = "Bộ quét không trả lời, đang thử lại"


# Lịch


def _next_period(repeat, day):
    if repeat == Repeat.WEEK:
        return day + timedelta(days=7 - day.weekday())
    return (day.replace(day=1) + timedelta(days=32)).replace(day=1)


def next_due(scope, row, now):
    """Lúc dải này tự chạy lần tới. None nếu không đặt lịch, chưa có khung giờ."""
    if not row.repeat:
        return None
    last = row.scans.filter(user=None).values_list("created_at", flat=True).first()
    if last:
        begin = _next_period(row.repeat, timezone.localdate(last))
        begin = timezone.make_aware(datetime.combine(begin, time()))
        now = max(now, begin, last + APART)
    return scope.next_open(now)


def enqueue(row, user, now=None):
    """Xếp hàng một lần quét. None nếu dải này đang có lần quét chưa xong."""
    try:
        with transaction.atomic():
            return Scan.objects.create(
                range=row,
                network=row.network,
                depth=row.depth,
                user=user,
                created_at=now or timezone.now(),
            )
    except IntegrityError:
        return None


def _start_due(scope, now):
    if not scope.settings.is_on or not scope.is_open(now):
        return
    for row in scope.ranges:
        if row.repeat and not consent_problem(row, timezone.localdate(now)):
            due = next_due(scope, row, now)
            if due and due <= now:
                enqueue(row, None, now)


# Từng bước của một lần quét


def _keep(scan, *names):
    """Lưu tiến độ. Không bao giờ ghi state, vì web có thể vừa đổi nó thành Đang dừng."""
    scan.save(update_fields=[*names, "note"])


def _release(scan, note=""):
    scan.job, scan.job_kind, scan.job_hosts, scan.note = "", "", [], note
    scan.job_percent = 0
    _keep(scan, "job", "job_kind", "job_hosts", "job_percent", "tries")


def _finish(scan, state, now, note=""):
    Scan.objects.filter(pk=scan.pk).update(
        state=state, ended_at=now, note=note[:300], job="", job_kind="", job_hosts=[]
    )
    text = f"Quét {scan.network}: {state.label.lower()}{f'. {note}' if note else ''}"
    record(AuditEvent.Action.UPDATE, text, obj=scan)


def _greenbone():
    row = Greenbone.load()
    return row.link if row else None


def _halt(scan):
    """Bảo bộ quét dừng lượt đang chạy. Bộ quét vừa khởi động lại thì tự nối vào Greenbone dọn."""
    link = _greenbone() if scan.job_kind == Depth.DEEP else None
    return client.call("stop", job=scan.job, **({"greenbone": link} if link else {}))


def _stop(scan, now, why):
    note = why
    if scan.job:
        try:
            answer = _halt(scan)
        except client.ScannerDown:
            note = f"{why}. Bộ quét không trả lời, nếu còn chạy thì tự dừng trong 3 phút"
        else:
            if answer.get("is_running") and scan.tries < MOST_WAITS:
                scan.tries += 1
                return _keep(scan, "tries")
            if answer.get("is_running") or answer.get("problem"):
                note = f"{why}. Chưa chắc Greenbone đã dừng, mở trang Greenbone để xem"
    _finish(scan, State.STOPPED, now, note)


def _again(scan, now, why):
    """Lượt vừa giao hỏng. Thử lại vài lần rồi bỏ qua nhóm máy đó, hoặc dừng hẳn."""
    scan.tries += 1
    log.warning("Lần quét %d, lượt %s hỏng: %s", scan.pk, scan.job_kind, why)
    if scan.tries < MOST_TRIES:
        return _release(scan, f"{why}. Đang thử lại")
    if scan.job_kind == "find":
        return _finish(scan, State.FAILED, now, why)
    hosts = scan.hosts.filter(ip__in=scan.job_hosts)
    if scan.job_kind == Depth.DEEP:
        hosts.update(deep=Deep.FAILED)
        scan.deep_error = why[:300]
        _keep(scan, "deep_error")
    else:
        hosts.update(state=HostState.FAILED)
    scan.tries = 0
    _release(scan)


def _devices(scan, addresses):
    """Thiết bị theo IP quản trị. Hai địa điểm trùng IP thì lấy đúng địa điểm của dải."""
    found = defaultdict(list)
    for device in Device.objects.filter(is_active=True, mgmt_ip__in=addresses):
        found[device.mgmt_ip].append(device)
    site = scan.range.site_id if scan.range else None
    chosen = {}
    for address, devices in found.items():
        near = [device for device in devices if device.site_id == site] or devices
        if len(near) == 1:
            chosen[address] = near[0]
    return chosen


def _take_found(scan, hosts):
    addresses = sorted({host["ip"] for host in hosts} & set(scan.job_hosts))
    devices = _devices(scan, addresses)
    ScanHost.objects.bulk_create(
        [ScanHost(scan=scan, ip=ip, device=devices.get(ip)) for ip in addresses],
        ignore_conflicts=True,
    )
    scan.blocks_done += 1
    _keep(scan, "blocks_done")


PORT_SHOWN = ("port", "service", "guess", "product", "version", "is_tls")


def _prefixes(host):
    """Đầu khoá của mọi phát hiện trên máy này: theo thiết bị nếu đã khai, luôn có theo IP."""
    at_ip = f"scan:{host.ip}:"
    return (f"scan:d{host.device_id}:" if host.device_id else at_ip), at_ip


def _covers(host):
    # Máy lạ vừa được khai vào danh mục thì mục cũ ghi theo IP cũng khép lại.
    prefix, at_ip = _prefixes(host)
    return Q(key__startswith=prefix) | Q(key__startswith=at_ip)


def _take_looked(scan, hosts, now):
    results = {host["ip"]: host for host in hosts}
    seen, covered = [], Q(pk__in=[])
    for host in scan.hosts.filter(ip__in=scan.job_hosts).select_related("device"):
        result = results.get(host.ip) or {"ports": [], "scripts": {}, "is_cut": False}
        host.ports = [{name: port[name] for name in PORT_SHOWN} for port in result["ports"]]
        if result["is_cut"]:
            host.state = HostState.PARTIAL
        else:
            host.state = HostState.DONE if host.ports else HostState.SILENT
        weak = rules.read(result, now)
        host.found = len(weak)
        host.save()
        prefix, _ = _prefixes(host)
        for code, evidence in weak.items():
            rule = rules.RULES[code]
            seen.append(
                Seen(
                    key=prefix + code,
                    level=rule.level,
                    title=rule.title,
                    device_id=host.device_id,
                    place=host.ip,
                    why=rule.why,
                    evidence=f"IP {host.ip}\n{evidence}",
                    fix=rule.fix,
                    link=rule.link,
                    mark=evidence,
                )
            )
        if host.state == HostState.DONE:
            covered |= _covers(host)
    # Lỗi do Greenbone tìm ra thì chỉ lần quét sâu mới nói được là còn hay hết.
    report(Source.SCAN, seen, covered & ~Q(key__contains=deep.MARK), now)


def _take_deep(scan, hosts, now):
    results = {host["ip"]: host["results"] for host in hosts}
    seen, covered = [], Q(pk__in=[])
    for host in scan.hosts.filter(ip__in=scan.job_hosts).select_related("device"):
        prefix, _ = _prefixes(host)
        still_there = Finding.objects.filter(key__startswith=prefix).exclude(
            state__in=(FindingState.WAITING, FindingState.FIXED)
        )
        known = [key.removeprefix(prefix) for key in still_there.values_list("key", flat=True)]
        found = deep.read(host, prefix, results.get(host.ip, []), known)
        seen += found
        host.deep = Deep.DONE
        host.found += len(found)
        host.save(update_fields=["deep", "found"])
        if host.state == HostState.DONE:
            covered |= _covers(host)
    report(Source.SCAN, seen, covered & Q(key__contains=deep.MARK), now)


def _absorb(scan, hosts, now):
    with transaction.atomic():
        if scan.job_kind == "find":
            _take_found(scan, hosts)
        elif scan.job_kind == Depth.DEEP:
            _take_deep(scan, hosts, now)
        else:
            _take_looked(scan, hosts, now)
        scan.tries = 0
        _release(scan)


def _poll(scan, scope, now):
    """Hỏi lượt đang chạy. True nếu bộ quét đã rảnh."""
    refused = next((why for ip in scan.job_hosts if (why := scope.refusal(ip, now))), "")
    if refused:
        if _halt(scan).get("is_running"):
            return False
        _release(scan, refused)
        return True
    answer = client.call("state", job=scan.job)
    if answer.get("is_running"):
        scan.job_percent = answer.get("percent", 0)
        _keep(scan, "job_percent")
        return False
    if answer.get("hosts") is None:
        _again(scan, now, answer.get("error") or "Bộ quét khởi động lại giữa chừng")
        # Nghỉ một nhịp, tránh hỏng liên tiếp trong một giây.
        return False
    _absorb(scan, answer["hosts"], now)
    return True


def _hand_over(scan, kind, addresses, now, **more):
    scan.job = f"{scan.pk}-{secrets.token_hex(4)}"
    scan.job_kind, scan.job_hosts, scan.note = kind, addresses, ""
    # Ghi trước khi giao: canh-bao tắt đúng lúc này thì lần sau vẫn biết đã giao gì.
    _keep(scan, "job", "job_kind", "job_hosts")
    try:
        answer = client.call("start", job=scan.job, kind=kind, targets=addresses, **more)
    except client.ScannerRefused:
        return _again(scan, now, "Bộ quét từ chối danh sách địa chỉ")
    except client.ScannerDown:
        return _release(scan, DOWN)
    if not answer.get("is_started"):
        _release(scan)


def _next_block(scan, scope, now):
    network = ipaddress.ip_network(scan.network)
    while scan.tried < scan.size:
        first = scan.blocks_done * BLOCK
        block = [str(network[n]) for n in range(first, min(first + BLOCK, scan.size))]
        if allowed := [ip for ip in block if not scope.refusal(ip, now)]:
            return allowed
        scan.blocks_done += 1
        _keep(scan, "blocks_done")
    return []


def _next_hosts(hosts, scope, now, **refused):
    chosen = []
    for host in hosts:
        if scope.refusal(host.ip, now):
            ScanHost.objects.filter(pk=host.pk).update(**refused)
            continue
        chosen.append(host.ip)
        if len(chosen) == MOST_HOSTS:
            break
    return chosen


def _report_strangers(scan, now):
    """Một mục cho cả dải, để máy khách nhận IP động không thành hàng trăm mục."""
    if scan.range_id is None:
        return
    key = f"scan:la:{scan.range_id}"
    strangers = [str(ip) for ip in scan.hosts.filter(device=None).values_list("ip", flat=True)]
    seen = []
    if strangers:
        seen.append(
            Seen(
                key=key,
                level=Level.LOW,
                title=f"{len(strangers)} máy chưa có trong danh mục thiết bị",
                place=f"Dải {scan.network}",
                why="Máy không ai biết thì không ai vá, không ai theo dõi. Cũng có thể là thiết bị "
                "lạ cắm vào mạng.",
                evidence="\n".join(strangers[:SHOWN_IPS]),
                fix="1. Mở lần quét gần nhất để xem cổng, dịch vụ của từng máy.\n"
                "2. Thiết bị của công ty thì thêm vào danh mục, ghi IP quản trị.\n"
                "3. Không nhận ra máy nào thì tra MAC trên switch, tìm chỗ cắm dây.\n"
                "4. Dải chỉ có máy nhân viên thì ghi Không ảnh hưởng kèm lý do.",
                link="https://www.cisecurity.org/controls/"
                "inventory-and-control-of-enterprise-assets",
            )
        )
    report(Source.SCAN, seen, Q(key=key), now)


def _deep_note(scan, link):
    if link is None:
        return "Chưa quét sâu được vì chưa nối Greenbone, mới có kết quả quét thường"
    failed = scan.hosts.filter(deep=Deep.FAILED).count()
    return f"Không quét sâu được {failed} máy: {scan.deep_error}" if failed else ""


def _answer_check(now):
    """Trang Kết nối Greenbone vừa xin thử. Web không có đường mạng tới bộ quét."""
    row = Greenbone.objects.filter(asked_at__isnull=False).first()
    if row is None:
        return
    feed, error = "", "Phải nhập lại mật khẩu"
    if link := row.link:
        try:
            answer = client.call("check", wait=CHECK_WAIT, greenbone=link)
            feed, error = answer.get("feed", ""), answer.get("error", "")
        except client.ScannerDown:
            error = "Bộ quét không trả lời. Xem: docker compose ps bo-quet"
        except client.ScannerRefused:
            error = "Bộ quét không nhận địa chỉ này"
    # Vừa sửa khai báo trong lúc đang thử thì kết quả này đã cũ, để nhịp sau thử lại.
    Greenbone.objects.filter(pk=row.pk, asked_at=row.asked_at).update(
        asked_at=None, checked_at=now, feed=feed[:20], error=error[:300]
    )


def _step(scan, scope, now):
    if scan.state == State.STOPPING:
        return _stop(scan, now, "Dừng theo yêu cầu")
    if not scope.settings.is_on:
        return _stop(scan, now, "Bộ quét đang tắt")
    if scan.job and not _poll(scan, scope, now):
        return None
    row = next((row for row in scope.ranges if row.pk == scan.range_id), None)
    if row is None or row.network != scan.network:
        return _stop(scan, now, "Dải này đã bị bỏ hoặc sửa")
    if problem := consent_problem(row, timezone.localdate(now)):
        return _stop(scan, now, problem)
    if scan.started_at and now - scan.started_at > LONGEST:
        return _finish(scan, State.STOPPED, now, "Quá 8 ngày vẫn chưa quét hết dải")
    if not scope.is_open(now):
        return None
    if scan.state == State.WAITING:
        Scan.objects.filter(pk=scan.pk, state=State.WAITING).update(
            state=State.RUNNING, started_at=now
        )
        record(AuditEvent.Action.UPDATE, f"Bắt đầu quét {scan.network}", obj=scan)
    if block := _next_block(scan, scope, now):
        return _hand_over(scan, "find", block, now)
    found = scan.hosts.filter(state=HostState.FOUND)
    if hosts := _next_hosts(found, scope, now, state=HostState.REFUSED):
        return _hand_over(scan, "look", hosts, now)
    note = ""
    if scan.depth == Depth.DEEP:
        looked = scan.hosts.filter(state__in=LOOKED, deep=Deep.NOT_YET)
        link = _greenbone()
        if link and (hosts := _next_hosts(looked, scope, now, deep=Deep.REFUSED)):
            return _hand_over(scan, Depth.DEEP, hosts, now, greenbone=link)
        note = _deep_note(scan, link)
    _report_strangers(scan, now)
    return _finish(scan, State.DONE, now, note)


def tick(now=None):
    now = now or timezone.now()
    _answer_check(now)
    scope = Scope.load()
    _start_due(scope, now)
    active = Scan.objects.filter(state__in=Scan.ACTIVE).select_related("range").order_by("pk")
    # Tắt công tắc hoặc bấm dừng thì xử lý hết, còn lại mỗi lúc chỉ một lần quét.
    ending = [s for s in active if s.state == State.STOPPING or not scope.settings.is_on]
    going = [s for s in active if s not in ending]
    going.sort(key=lambda scan: scan.state != State.RUNNING)
    for scan in ending + going[:1]:
        try:
            _step(scan, scope, now)
        except client.ScannerDown:
            log.warning("Bộ quét không trả lời")
            scan.note = DOWN
            _keep(scan)
