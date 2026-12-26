"""Ai đang vào thiết bị từ chỗ lạ, ai đang dò mật khẩu, nguồn nào gửi nhật ký bất thường.

theo-doi ghi vào bảng Alarm, canh-bao đọc bảng đó để mở sự cố (alerts/access_rules.py).
Syslog giả mạo được nên mỗi thiết bị nhiều nhất một dòng cho mỗi loại, tin gửi đi không ghi địa chỉ.
"""

from datetime import timedelta

from accounts.models import KnownPlace
from inventory.models import Device
from ipam.models import IpAddress
from logs import store

from .models import Alarm, Seen

Kind = Alarm.Kind
# Địa chỉ từng đăng nhập EveSystem trong 90 ngày, hoặc từng vào thiết bị nào đó trước đây hơn
# 7 ngày, là quen. Vừa thấy hôm qua thì chưa, để kẻ lạ quay lại vẫn bị báo.
KNOWN_FOR = timedelta(days=90)
FAMILIAR_AFTER = timedelta(days=7)
LOGIN_LASTS = timedelta(hours=1)

WINDOW = timedelta(minutes=10)
LASTS = timedelta(minutes=15)
MOST_WRONG = 5
GUESS_EVERY = timedelta(minutes=1)
VOLUME_EVERY = timedelta(minutes=5)
# Trong 10 phút. FortiGate ghi mọi kết nối của khoảng 100 người dùng vẫn dưới mức này.
BURST_FLOOR = 50_000
BURST_TIMES = 10


def raise_alarm(kind, device, now, lasts, *, is_urgent=False):
    """Mở mới hoặc kéo dài. Đã nặng thì giữ nguyên là nặng cho tới lúc hết."""
    row = Alarm.objects.filter(kind=kind, device=device).first() or Alarm(kind=kind, device=device)
    if row.until is None or row.until <= now:
        row.began_at, row.is_urgent = now, False
    row.until, row.is_urgent = now + lasts, row.is_urgent or is_urgent
    row.save()


def _alarmed(kind, now):
    return set(Alarm.objects.filter(kind=kind, until__gt=now).values_list("device_id", flat=True))


def _strange(addresses, now):
    known = KnownPlace.objects.filter(ip__in=addresses, seen_at__gt=now - KNOWN_FOR)
    old = Seen.objects.filter(
        kind=Seen.Kind.LOGIN, address__in=addresses, at__lt=now - FAMILIAR_AFTER
    )
    return (
        addresses
        - set(known.values_list("ip", flat=True))
        - set(old.values_list("address", flat=True))
    )


def answer_logins(rows, now):
    """rows: các dòng Seen vừa đọc được. Không tính việc do chính EveSystem làm."""
    direct = [row for row in rows if not row.is_own]
    logins = [row for row in direct if row.kind == Seen.Kind.LOGIN]
    guessed = _alarmed(Kind.GUESS, now)
    for device in {row.device for row in logins if row.device_id in guessed}:
        raise_alarm(Kind.GUESS, device, now, LOGIN_LASTS, is_urgent=True)
    strange = _strange({row.address for row in logins if row.address}, now)
    for device in {row.device for row in logins if row.address in strange}:
        raise_alarm(Kind.LOGIN, device, now, LOGIN_LASTS)
    edited = {row.device for row in direct if row.kind == Seen.Kind.EDIT}
    entered = _alarmed(Kind.LOGIN, now)
    for device in {device for device in edited if device.pk in entered}:
        raise_alarm(Kind.LOGIN, device, now, LOGIN_LASTS, is_urgent=True)


def _look(now, back):
    return store.Look(start=store.stamp(now - back), end=store.stamp(now))


def watch_guesses(places, now):
    """places: {địa chỉ: thiết bị} đang nghe."""
    look = store.Look(
        start=store.stamp(now - WINDOW), end=store.stamp(now), addresses=tuple(places)
    )
    wrong = {}
    for address, count in store.failures(look):
        if device := places.get(address):
            wrong[device] = wrong.get(device, 0) + count
    for device, count in wrong.items():
        if count >= MOST_WRONG:
            raise_alarm(Kind.GUESS, device, now, LASTS)


def _owners():
    rows = IpAddress.objects.exclude(device=None).select_related("device")
    found = {row.address: row.device for row in rows}
    return found | {row.mgmt_ip: row for row in Device.objects.exclude(mgmt_ip=None)}


def watch_volume(now):
    owners, day = _owners(), timedelta(days=1)
    lately = dict(store.loudest(_look(now, WINDOW), 1000))
    if any(address not in owners for address in lately):
        raise_alarm(Kind.SOURCE, None, now, LASTS)
    loud = {address: count for address, count in lately.items() if count >= BURST_FLOOR}
    if not loud:
        return
    before = dict(store.loudest(_look(now, day), 1000))
    for address, count in loud.items():
        usual = (before.get(address, count) - count) / (day / WINDOW - 1)
        if count >= BURST_TIMES * usual:
            raise_alarm(Kind.BURST, owners.get(address), now, LASTS)
