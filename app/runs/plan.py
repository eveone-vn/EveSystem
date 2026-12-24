"""Soạn đúng những lệnh sẽ gửi tới từng thiết bị, xét từng điều kiện trước khi được chạy.

Trang duyệt, bộ chạy lệnh cùng dùng file này nên hai nơi luôn theo một luật.
"""

import logging
from dataclasses import asdict, dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from connect.models import DeviceAccount
from directory.models import Controller
from inventory.models import Device
from playbooks import content as contents
from playbooks.rules import Level, Platform, Refused, check

from .models import Event, Proof, Run, Schedule, Target

log = logging.getLogger("eve.runs")
LATE = timedelta(minutes=30)
Kind = DeviceAccount.Platform
PLATFORMS = {
    Kind.MIKROTIK: Platform.MIKROTIK,
    Kind.FORTIGATE: Platform.FORTIGATE,
    Kind.CISCO_IOS: Platform.CISCO,
    Kind.RUIJIE: Platform.RUIJIE,
    Kind.ARUBA_CX: Platform.ARUBA_CX,
    Kind.ARUBA_SWITCH: Platform.ARUBA_S,
    Kind.LINUX: Platform.LINUX,
    Kind.WINDOWS: Platform.WINDOWS,
}
# Hai hãng đã thử chạy, thử hoàn tác trong môi trường phát triển. Hãng khác phải có hồ sơ thử.
TESTED = {
    Platform.MIKROTIK: "RouterOS 7.24.8 bản ảo (CHR), ngày 24/12/2026",
    Platform.LINUX: "Debian 13, OpenSSH, ngày 24/12/2026",
}


def change_refusal(platform, *, verify=False):
    """Vì sao hãng này chưa được chạy lệnh thay đổi. verify: đối chiếu chữ ký của hồ sơ."""
    proof = Proof.objects.filter(platform=platform).first()
    name = Platform(platform).label
    if proof is None:
        return "" if platform in TESTED else f"{name} chưa có hồ sơ thử, mới chạy được lệnh đọc"
    if verify and not proof.is_signed:
        return f"Hồ sơ thử của {name} không có chữ ký hợp lệ"
    return "" if proof.is_good else f"Lần thử gần nhất của {name} không đạt"


@dataclass
class Choice:
    """Một thiết bị có thể chọn cho kịch bản, hoặc vì sao không chọn được."""

    device: Device
    platform: str = ""
    refusal: str = ""


def _refusal(device, accounts, platform, level, locked):
    admin = accounts.get(DeviceAccount.Purpose.ADMIN)
    if not device.mgmt_ip:
        return "Chưa có IP quản trị"
    if accounts[DeviceAccount.Purpose.READ].kind == DeviceAccount.Kind.ASK:
        return "Tài khoản Đọc cấu hình chưa lưu mật khẩu"
    if level != Level.CHANGE:
        return ""
    if locked[platform]:
        return locked[platform]
    if admin is None or admin.protocol != DeviceAccount.Protocol.SSH:
        return "Chưa khai báo tài khoản Quản trị qua SSH"
    if admin.kind == DeviceAccount.Kind.ASK:
        return "Tài khoản Quản trị chưa lưu mật khẩu"
    return ""


def _ad_refusal(controller, level, locked, by_schedule):
    if by_schedule:
        return "Active Directory phải nhập mật khẩu mỗi lần nên không đặt lịch được"
    if not controller.device.mgmt_ip:
        return "Chưa có IP quản trị"
    if level != Level.CHANGE:
        return ""
    return locked or ("" if controller.unlock_user else "Chưa khai báo tài khoản mở khoá")


def choices(platforms, level, *, verify=False, only=None, by_schedule=False):
    """Mọi thiết bị thuộc các hãng này, đã biết hãng nhờ tài khoản Đọc cấu hình.

    Domain Controller thì biết nhờ phần khai báo riêng ở trang Active Directory.
    """
    kinds = {kind for kind, platform in PLATFORMS.items() if platform in platforms}
    rows = DeviceAccount.objects.filter(
        device__is_active=True, device__in=_device_ids(kinds)
    ).select_related("device__site")
    if only is not None:
        rows = rows.filter(device__in=only)
    accounts = {}
    for row in rows:
        accounts.setdefault(row.device, {})[row.purpose] = row
    locked = {platform: change_refusal(platform, verify=verify) for platform in platforms}
    found = []
    for device, mine in accounts.items():
        platform = PLATFORMS[mine[DeviceAccount.Purpose.READ].platform]
        found.append(Choice(device, platform, _refusal(device, mine, platform, level, locked)))
    if Platform.AD in platforms:
        rows = Controller.objects.filter(device__is_active=True).select_related("device__site")
        for row in rows if only is None else rows.filter(device__in=only):
            if row.device not in accounts:
                problem = _ad_refusal(row, level, locked[Platform.AD], by_schedule)
                found.append(Choice(row.device, Platform.AD, problem))
    return sorted(found, key=lambda choice: (bool(choice.refusal), choice.device.name))


def _device_ids(kinds):
    reading = DeviceAccount.objects.filter(purpose=DeviceAccount.Purpose.READ, platform__in=kinds)
    return reading.values("device")


def lines(content, platform, values):
    """Từng bước, dạng lưu được vào cơ sở dữ liệu."""
    return [
        asdict(line) | {"level": str(line.level)}
        for line in contents.build(content, platform, values)
    ]


@transaction.atomic
def ask(version, values, devices, *, signer=None, undo_of=None, **more):
    """Ghi yêu cầu chạy. signer ký yêu cầu, chưa ký thì lệnh thay đổi không chạy được."""
    more = {"level": version.level} | more
    run = Run.objects.create(
        version=version, digest=version.digest, values=values, undo_of=undo_of, **more
    )
    for position, (device, platform) in enumerate(devices):
        Target.objects.create(
            run=run,
            position=position,
            device=device,
            platform=platform,
            lines=undo_lines(undo_of) if undo_of else lines(version.content, platform, values),
        )
    if signer:
        signer(run)
    return run


def run_schedules(now=None):
    """Lập lần chạy cho lịch đã tới giờ. Bộ chạy lệnh nghỉ quá lâu thì bỏ lần đã lỡ."""
    now = now or timezone.now()
    due = Schedule.objects.filter(is_on=True, next_at__lte=now)
    for schedule in due.select_related("playbook"):
        planned = schedule.next_at
        Schedule.objects.filter(pk=schedule.pk).update(next_at=schedule.after(now))
        if now - planned > LATE:
            continue
        try:
            _ask_scheduled(schedule, now)
        except (Refused, KeyError) as problem:
            log.error("Không lập được lần chạy theo lịch %s: %s", schedule.pk, problem)


@transaction.atomic
def _ask_scheduled(schedule, now):
    """Thiết bị chưa sẵn sàng vẫn có một dòng Không chạy, để không ai tưởng là đã kiểm tra."""
    version, devices = schedule.playbook.latest, schedule.devices.filter(is_active=True)
    known = {
        choice.device.pk: choice
        for choice in choices(
            contents.platforms(version.content), Level.READ, only=devices, by_schedule=True
        )
    }
    ready = [c for c in known.values() if not c.refusal]
    picked = [(choice.device, choice.platform) for choice in ready]
    run = ask(version, schedule.values, picked, schedule=schedule, asked_at=now)
    left = [device for device in devices if device.pk not in {c.device.pk for c in ready}]
    for position, device in enumerate(left, len(picked)):
        choice = known.get(device.pk)
        Target.objects.create(
            run=run,
            position=position,
            device=device,
            platform=choice.platform if choice else "",
            lines=[],
            state=Target.State.SKIPPED,
            note=choice.refusal if choice else "Kịch bản không có bước cho thiết bị này",
            ended_at=now,
        )


def undo_lines(target):
    """Lệnh đưa thiết bị về như trước lần chạy này, bước làm sau thì quay về trước.

    Bước một dòng mà thiết bị đã báo lỗi thì coi như chưa đổi gì, bỏ qua. Nếu không, thêm một mục đã
    có sẵn bị từ chối, rồi lệnh hoàn tác lại xoá mất mục có từ trước đó.
    """
    sent, refused, undone = {}, set(), set()
    if target.events.filter(kind=Event.Kind.BACK).exists():
        return []
    for event in target.events.exclude(step=None):
        if event.is_undo:
            if event.kind == Event.Kind.OK:
                undone.add(event.step)
        elif event.kind == Event.Kind.SENT:
            sent[event.step] = target.lines[event.step]
        elif event.kind == Event.Kind.BAD:
            refused.add(event.step)
    found = []
    for step, line in sorted(sent.items(), reverse=True):
        if line["level"] != Level.CHANGE or not line["undo"] or step in undone:
            continue
        if step in refused and "\n" not in line["command"]:
            continue
        found.append(
            {
                "title": f"Hoàn tác: {line['title']}",
                "command": line["undo"],
                "expect": contents.OK,
                "value": "",
                "undo": "",
                "no_undo": "Đây đã là lệnh hoàn tác",
                "level": str(Level.CHANGE),
            }
        )
    return found


def changes(rows):
    return sum(1 for line in rows if line["level"] == Level.CHANGE)


def wrong_lines(run, target):
    """Đối chiếu lệnh đã lưu với kịch bản, ngay trước khi chạy."""
    try:
        for line in target.lines:
            check(target.platform, line["command"])
        if run.undo_of_id:
            wanted = undo_lines(run.undo_of)
        else:
            wanted = lines(run.version.content, target.platform, run.values)
    except Refused as problem:
        return problem.message
    return "" if wanted == target.lines else "Lệnh đã lưu khác với kịch bản đã duyệt"
