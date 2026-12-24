"""Mã MFA từ ứng dụng xác thực, mã dự phòng dùng một lần."""

import secrets
from math import ceil

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django_otp import verify_token
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken

from .models import AppDevice, Passkey

CODE_COUNT = 8
# Bỏ các ký tự dễ nhìn nhầm: 0 với o, 1 với l, i.
ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"


def _digest(code):
    # Cơ sở dữ liệu chỉ giữ mã băm. Cột của thư viện dài tối đa 16 ký tự.
    clean = "".join(c for c in code.lower() if c in ALPHABET)
    return salted_hmac("eve.backup-code", clean, algorithm="sha256").hexdigest()[:16]


def totp_device(user):
    return AppDevice.objects.filter(user=user, confirmed=True).first()


def pending_device(user):
    """Thiết bị đang cài dở. Dùng lại để tải lại trang không làm đổi mã QR."""
    device = AppDevice.objects.filter(user=user, confirmed=False).first()
    if device and device.is_broken:
        device.delete()
        device = None
    return device or AppDevice.new(user)


def backup_device(user):
    return StaticDevice.objects.filter(user=user, confirmed=True).first()


def codes_left(user):
    return StaticToken.objects.filter(device__user=user).count()


@transaction.atomic
def new_backup_codes(user):
    """Tạo bộ mã mới, bộ cũ mất hiệu lực. Chỉ trả về một lần, không lưu nguyên văn."""
    device, _ = StaticDevice.objects.get_or_create(
        user=user, confirmed=True, defaults={"name": "Mã dự phòng"}
    )
    device.token_set.all().delete()
    codes = ["".join(secrets.choice(ALPHABET) for _ in range(10)) for _ in range(CODE_COUNT)]
    StaticToken.objects.bulk_create(StaticToken(device=device, token=_digest(c)) for c in codes)
    return [f"{c[:5]}-{c[5:]}" for c in codes]


BROKEN = (
    "Không đọc được khoá MFA, thường do khôi phục sang máy mới. "
    "Chạy lệnh dat_lai_mfa trên VM rồi đăng nhập lại để cài MFA mới."
)


def refusal(user, device):
    """Lý do chưa nhận mã lúc này, rỗng là nhận."""
    totp = totp_device(user)
    # Mã dự phòng cũng băm bằng khoá trong .env, khoá đó đổi thì cả hai cách cùng hỏng.
    return BROKEN if totp and totp.is_broken else wait_text(device)


def wait_text(device):
    """Sau mỗi lần sai, thư viện bắt chờ lâu gấp đôi. Đang chờ thì mã đúng cũng bị từ chối.

    Trả về lời nhắc kèm thời gian còn lại, rỗng là không phải chờ.
    """
    allowed, detail = device.verify_is_allowed() if device else (True, None)
    if allowed:
        return ""
    left = ceil((detail["locked_until"] - timezone.now()).total_seconds())
    amount = f"{max(left, 1)} giây" if left < 60 else f"{ceil(left / 60)} phút"
    return f"Vừa nhập sai. Chờ {amount} rồi thử lại."


def clear_wait(user):
    for model in (AppDevice, StaticDevice):
        for device in model.objects.filter(user=user):
            device.throttle_reset()


def check(user, device, code):
    """Trả về thiết bị nếu mã đúng. Có khoá dòng nên hai lần gửi cùng lúc không dùng chung mã."""
    if device is None:
        return None
    if isinstance(device, StaticDevice):
        value = _digest(code)
    else:
        value = "".join(code.split())
        if not (value.isascii() and value.isdigit() and len(value) == 6):
            value = "sai"
    return verify_token(user, device.persistent_id, value)


@transaction.atomic
def reset(user):
    AppDevice.objects.filter(user=user).delete()
    StaticDevice.objects.filter(user=user).delete()
    Passkey.objects.filter(user=user).delete()
