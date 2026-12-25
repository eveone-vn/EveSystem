import logging
from datetime import timedelta

from axes.signals import user_locked_out
from django.contrib.auth import get_user_model
from django.db import transaction
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from access import scope
from access.models import Ask
from access.signals import approved, asked, joined
from accounts.signals import guessed, passkey_added
from configs.signals import config_failed
from delivery import outbox
from journal.signals import config_changed, devices_silent
from rescue.signals import copy_failed
from vault.signals import host_key_changed, secret_revealed
from wall.signals import wall_moved

from .models import AlertSettings, Message
from .words import link

log = logging.getLogger("eve.alerts")
# Có người dò mật khẩu liên tục thì không để họ làm hết hạn mức tin Zalo.
MAX_PER_HOUR = 5
# Syslog giả mạo được, nên tin hỏi lý do cũng có mức tối đa.
MAX_CHANGES = 12


def _send(lines, path, now, kind=Message.Kind.SECURITY):
    text = "\n".join([*lines, f"Xem: {link(path)}"])
    # Người đang mở trang có thể chỉ thấy một chi nhánh, còn tin thì gửi cho người quản trị.
    with scope.everything():
        message = Message.objects.create(
            kind=kind, due_at=now, released_at=now, subject=lines[0], text=text
        )
        outbox.queue(lines[0], text, message)


def _tell(lines, path):
    """Tin không gửi được thì trang đang mở vẫn phải trả lời như thường."""
    now = timezone.now()
    try:
        with transaction.atomic():
            _send(
                [lines[0], f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}", *lines[1:]], path, now
            )
    except Exception:
        log.exception("Chưa xếp được tin: %s", lines[0])


def _told_lately(subject):
    since = timezone.now() - timedelta(hours=1)
    return Message.objects.filter(subject=subject, released_at__gt=since).exists()


@receiver(user_locked_out)
def on_locked_out(username, **_):
    """Mỗi lần khoá một tin. Tin không có tên tài khoản, địa chỉ IP."""
    if not get_user_model().objects.filter(username=username or "").exists():
        return
    now = timezone.now()
    try:
        with transaction.atomic():
            recent = Message.objects.filter(
                kind=Message.Kind.SECURITY, released_at__gt=now - timedelta(hours=1)
            ).count()
            if recent >= MAX_PER_HOUR:
                return
            lines = [
                "KHẨN CẤP: tài khoản EveSystem bị tạm khoá 15 phút",
                f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
                "Nhập sai mật khẩu hoặc mã MFA 5 lần liên tiếp.",
                "Không phải mình thì xem ai đang thử, đổi mật khẩu.",
            ]
            if recent == MAX_PER_HOUR - 1:
                lines.append("Đang có nhiều lần khoá, trong 1 giờ tới EveSystem không gửi thêm.")
            _send(lines, f"{reverse('kiem-toan')}?hanh-dong=locked", now)
    except Exception:
        # Không gửi được tin thì vẫn phải trả lời trang đăng nhập như thường.
        log.exception("Chưa xếp được tin báo khoá tài khoản")


@receiver(passkey_added)
def on_passkey_added(passkey, **_):
    """Có thêm một máy đăng nhập được thì luôn báo, không tính vào giới hạn mỗi giờ ở trên."""
    now = timezone.now()
    lines = [
        "Bảo mật: có máy mới đăng ký xác minh vào EveSystem",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        f"Máy: {passkey.name}, {passkey.how}",
        "Không phải mình thì gỡ máy đó, đổi mật khẩu ngay.",
    ]
    try:
        with transaction.atomic():
            _send(lines, reverse("xac-minh"), now)
    except Exception:
        log.exception("Chưa xếp được tin báo máy mới đăng ký")


@receiver(secret_revealed)
def on_secret_revealed(what, reason, **_):
    """Mỗi lần xem một tin, không giới hạn. Tin không có mật khẩu, địa chỉ IP."""
    now = timezone.now()
    lines = [
        "Bảo mật: vừa có người xem mật khẩu trong EveSystem",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        f"Đã xem: {what}",
        f"Lý do: {reason}",
        "Không phải mình thì đổi mật khẩu thiết bị, đổi mật khẩu EveSystem ngay.",
    ]
    try:
        with transaction.atomic():
            _send(lines, f"{reverse('kiem-toan')}?hanh-dong=reveal", now)
    except Exception:
        log.exception("Chưa xếp được tin báo xem mật khẩu")


@receiver(host_key_changed)
def on_host_key_changed(device, name, **_):
    now = timezone.now()
    lines = [
        f"KHẨN CẤP: {name} của {device.name} đã đổi",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        "EveSystem đã dừng kết nối, chưa gửi mật khẩu.",
        "Vừa thay thiết bị hoặc cài lại thì xác nhận lại. Không phải thì xem có máy giả mạo.",
    ]
    try:
        with transaction.atomic():
            _send(lines, device.get_absolute_url(), now)
    except Exception:
        log.exception("Chưa xếp được tin báo khoá máy chủ đổi")


@receiver(config_failed)
def on_config_failed(run, **_):
    now, what = timezone.now(), run.get_what_display().lower()
    lines = [
        f"Cảnh báo: chưa đọc được {what} của {run.device.name}",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        f"Lỗi: {run.error}",
        "Đã thử hai lần. Đêm mai EveSystem đọc lại.",
    ]
    try:
        with transaction.atomic():
            _send(lines, run.device.get_absolute_url(), now)
    except Exception:
        log.exception("Chưa xếp được tin báo lỗi đọc cấu hình")


@receiver(config_changed)
def on_config_changed(entry, **_):
    """Hỏi lý do. Tin không có tên tài khoản, địa chỉ IP, nội dung cấu hình."""
    if not AlertSettings.load().has_edit:
        return
    now, kind = timezone.now(), Message.Kind.CHANGE
    recent = Message.objects.filter(kind=kind, released_at__gt=now - timedelta(hours=1)).count()
    if recent >= MAX_CHANGES:
        return
    lines = [
        f"Cấu hình {entry.device.name} vừa thay đổi",
        f"Lúc: {timezone.localtime(entry.ended_at):%H:%M, %d/%m/%Y}",
        f"Cách sửa: {entry.get_how_display()}{f', bằng {entry.via}' if entry.via else ''}",
        f"Đã đổi: {entry.what}",
        "Mở đường dẫn để ghi lý do. Không phải mình sửa thì kiểm tra ngay ai đã vào thiết bị.",
    ]
    if recent == MAX_CHANGES - 1:
        lines.append("Có quá nhiều thay đổi, trong 1 giờ tới xem tiếp ở Nhật ký thay đổi.")
    try:
        with transaction.atomic():
            _send(lines, entry.get_absolute_url(), now, kind)
    except Exception:
        log.exception("Chưa xếp được tin báo thay đổi cấu hình")


@receiver(devices_silent)
def on_devices_silent(devices, **_):
    names = ", ".join(device.name for device in devices[:10])
    if len(devices) > 10:
        names += f", {len(devices) - 10} thiết bị khác"
    lines = [
        f"Cảnh báo: {len(devices)} thiết bị chưa báo tin đăng nhập về EveSystem",
        f"Thiết bị: {names}",
        "Có người vào sửa thẳng thì EveSystem không backup kịp. Bật gửi nhật ký trên thiết bị.",
    ]
    try:
        with transaction.atomic():
            _send(lines, reverse("backup-thiet-bi"), timezone.now(), Message.Kind.CHANGE)
    except Exception:
        log.exception("Chưa xếp được tin báo thiết bị chưa gửi nhật ký")


@receiver(copy_failed)
def on_copy_failed(place, error, **_):
    now = timezone.now()
    lines = [
        f"Cảnh báo: chưa chép được backup ra {place}",
        f"Lúc: {timezone.localtime(now):%H:%M, %d/%m/%Y}",
        f"Lỗi: {error}",
        "Backup trong EveSystem vẫn còn đủ. EveSystem thử lại sau mỗi 30 phút.",
    ]
    try:
        with transaction.atomic():
            _send(lines, reverse("chep-ra-ngoai"), now)
    except Exception:
        log.exception("Chưa xếp được tin báo lỗi chép ra ngoài")


@receiver(guessed)
def on_guessed(username, **_):
    """Mỗi giờ một tin, vì kẻ dò có thể đổi địa chỉ liên tục."""
    subject = "KHẨN CẤP: có người dò mật khẩu EveSystem từ nhiều địa chỉ"
    if _told_lately(subject) or not get_user_model().objects.filter(username=username).exists():
        return
    lines = [
        subject,
        "Đã chặn mọi địa chỉ lạ trong 15 phút. Máy đã từng đăng nhập vẫn vào được.",
        "Xem các địa chỉ đó trong nhật ký, chặn ở tường lửa.",
    ]
    _tell(lines, f"{reverse('kiem-toan')}?hanh-dong=login_failed")


@receiver(wall_moved)
def on_wall_moved(session, **_):
    subject = "Bảo mật: màn hình giám sát bị mở từ máy khác"
    if _told_lately(subject):
        return
    lines = [
        subject,
        "EveSystem đã từ chối. Màn hình đang chạy không bị ảnh hưởng.",
        "Vừa đổi máy, đổi mạng thì đăng nhập lại ở màn hình đó. Không phải thì đổi mật khẩu.",
    ]
    _tell(lines, reverse("man-hinh-ds"))


@receiver(asked)
def on_asked(ask, **_):
    lines = [
        f"Chờ duyệt: {ask.user.shown_name} xin {ask.get_risk_name().lower()}",
        f"Việc: {ask.what}",
        f"Lý do: {ask.reason}",
    ]
    _tell(lines, reverse("cho-duyet"))


@receiver(approved)
def on_approved(ask, **_):
    is_yes = ask.state == Ask.State.YES
    lines = [
        f"{'Đã duyệt' if is_yes else 'Từ chối'} yêu cầu của {ask.user.shown_name}",
        f"Việc: {ask.what}",
        f"Người trả lời: {ask.by.shown_name}{f', {ask.answer}' if ask.answer else ''}",
    ]
    if is_yes:
        lines.append("Dùng được một lần, trong 30 phút.")
    _tell(lines, reverse("cho-duyet"))


@receiver(joined)
def on_joined(user, **_):
    lines = [
        f"Tài khoản EveSystem của {user.shown_name} vừa kích hoạt",
        "Không phải người đó thì khoá tài khoản ngay.",
    ]
    _tell(lines, reverse("nhan-su-xem", args=[user.pk]))
