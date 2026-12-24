"""Đóng bản cứu hộ: một file 7z có mật khẩu, mở được bằng 7-Zip khi không còn EveSystem.

Chạy trong doc-cau-hinh, nơi có khoá mở file cấu hình.
"""

import io
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import py7zr
from django.conf import settings
from django.db import connection
from django.utils import timezone

from configs import bundle, files
from configs.models import ConfigCopy, ConfigRun, RestoreFile
from configs.runner import NIGHT
from inventory.models import Device
from vault.client import SecretLost, vault

from .models import Archive, Rescue

log = logging.getLogger("eve.rescue")
# Bản mới của những loại này thì đóng lại ngay, loại khác chờ tới đêm.
URGENT = (Device.Kind.FIREWALL, Device.Kind.ROUTER)
EVERY = timedelta(minutes=5)
# File .backup của MikroTik đã mã hoá, nén mạnh cũng không nhỏ hơn mà tốn bộ nhớ.
FILTERS = [
    {"id": py7zr.FILTER_LZMA2, "preset": 1},
    {"id": py7zr.FILTER_CRYPTO_AES256_SHA256},
]
INTRO = (
    "BẢN CỨU HỘ CẤU HÌNH THIẾT BỊ, EveSystem đóng lúc {at}",
    "",
    "File này có mật khẩu thật của thiết bị. Không gửi qua email, chat. Dùng xong thì xoá.",
    "Mỗi thiết bị một thư mục. Thư mục da-ghim là các bản đã ghim trong EveSystem.",
)


def folder():
    return Path(settings.RESCUE_ROOT)


def _copies():
    """Bản mới nhất của mỗi thiết bị đang dùng, mọi bản đã ghim."""
    rows = ConfigCopy.objects.select_related("device", "restore").order_by("device__name")
    # Đọc ra danh sách trước: đặt trong câu lọc thì Django bỏ thứ tự, DISTINCT lấy nhầm bản cũ.
    newest = list(
        ConfigCopy.objects.filter(device__is_active=True)
        .order_by("device_id", "-taken_at")
        .distinct("device_id")
        .values_list("pk", flat=True)
    )
    pinned = rows.filter(is_pinned=True, device__is_active=True).exclude(pk__in=newest)
    return [*rows.filter(pk__in=newest)], [*pinned]


def is_due(now):
    setup = Rescue.load()
    if not setup.password_at or not ConfigCopy.objects.exists():
        return False
    last = Archive.objects.first()
    if last is None or last.built_at < setup.password_at:
        return True
    if now - last.built_at < EVERY:
        return False
    urgent = {"device__kind__in": URGENT, "device__is_active": True}
    if ConfigCopy.objects.filter(taken_at__gt=last.built_at, **urgent).exists():
        return True
    restores = RestoreFile.objects.filter(taken_at__gt=last.built_at)
    if restores.filter(copy__device__kind__in=URGENT).exists():
        return True
    today = timezone.localtime(now).date()
    night = timezone.make_aware(datetime.combine(today, NIGHT))
    # Chờ đọc xong loạt ban đêm, quá một giờ thì không chờ nữa.
    waiting = ConfigRun.objects.waiting().filter(why=ConfigRun.Why.NIGHT, asked_at__gte=night)
    is_night_over = now >= night + timedelta(minutes=2) and not waiting.exists()
    return last.built_at < night and (is_night_over or now >= night + timedelta(hours=1))


def build(now=None):
    """Đóng file mới, mở lại kiểm tra rồi mới thay file cũ. Trả về dòng Archive."""
    now = now or timezone.now()
    password = vault().get(Rescue.PASSWORD)
    if not password:
        raise SecretLost
    root, day = folder(), timezone.localtime(now)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"EveSystem-cuu-ho_{day:%Y-%m-%d}.7z"
    draft = path.with_suffix(".tam")
    newest, pinned = _copies()
    sections, broken, used = [], [], set()
    try:
        with py7zr.SevenZipFile(
            draft, "w", filters=FILTERS, password=password, header_encryption=True
        ) as box:
            for copy in [*newest, *pinned]:
                try:
                    found, lines = bundle.items(copy)
                except files.FileBroken:
                    broken.append(str(copy))
                    continue
                place = bundle.safe_name(copy.device.name)
                # Hai thiết bị khác tên mà bỏ ký tự lạ xong thì giống nhau.
                if copy in newest and place.lower() in used:
                    place = f"{place}-{copy.device_id}"
                used.add(place.lower())
                if copy not in newest:
                    place = f"{place}/da-ghim"
                for item in found:
                    box.writef(io.BytesIO(item.data), f"{place}/{item.name}")
                sections.append(lines)
            if broken:
                sections.insert(0, ["Các bản bị hỏng trong kho nên không có ở đây:", *broken])
            intro = [line.format(at=f"{day:%H:%M %d/%m/%Y}") for line in INTRO]
            box.writestr(bundle.notes(sections, intro), bundle.READ_FIRST)
        with py7zr.SevenZipFile(draft, "r", password=password) as box:
            if box.testzip() is not None:
                raise ValueError("file 7z hỏng")
        draft.chmod(0o644)
        size = draft.stat().st_size
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)
    archive, _ = Archive.objects.update_or_create(
        name=path.name,
        defaults={
            "built_at": now,
            "done_at": timezone.now(),
            "size": size,
            "devices": len(newest),
        },
    )
    _drop_old()
    if broken:
        log.error("%d bản cấu hình hỏng, không đưa vào bản cứu hộ được", len(broken))
    return archive


def _drop_old():
    for archive in Archive.objects.all()[Archive.KEEP :]:
        (folder() / archive.name).unlink(missing_ok=True)
        archive.delete()


def tick(now=None):
    now = now or timezone.now()
    if not is_due(now):
        return
    setup = Rescue.load()
    try:
        build(now)
        setup.error = ""
    except SecretLost:
        setup.error = "Mật khẩu cứu hộ không còn trong kho, đặt lại mật khẩu"
    except Exception as error:
        log.exception("Chưa đóng được bản cứu hộ")
        setup.error = f"Chưa đóng được bản cứu hộ ({type(error).__name__})"
    Rescue.objects.filter(pk=1).update(error=setup.error)


class Keeper:
    """Đóng file ở một luồng riêng để không làm chậm việc backup trước khi mở phiên."""

    EVERY = timedelta(seconds=20)

    def __init__(self):
        self.pool, self.job = ThreadPoolExecutor(1), None
        self.looked_at = datetime.min.replace(tzinfo=UTC)

    def tick(self):
        now = timezone.now()
        if now - self.looked_at < self.EVERY or (self.job and not self.job.done()):
            return
        self.looked_at, self.job = now, self.pool.submit(self._run)

    def _run(self):
        try:
            tick()
        except Exception:
            log.exception("Lỗi khi xem có phải đóng bản cứu hộ không")
        finally:
            connection.close()
