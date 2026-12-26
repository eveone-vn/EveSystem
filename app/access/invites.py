"""Thư mời kích hoạt tài khoản, thư đặt lại mật khẩu.

Mật khẩu tạm chỉ nằm trong thư: cơ sở dữ liệu giữ bản băm, còn nội dung thư được niêm phong, gửi
xong hoặc quá hạn thì xoá.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import AppDevice, Passkey
from accounts.seal import SealBroken, seal, unseal
from accounts.signals import password_changed
from audit.log import record
from audit.models import AuditEvent
from delivery import senders
from delivery.models import CHANNEL_KEY, DeliverySettings
from delivery.senders import SendError

from .models import Invite, Member, digest

SUBJECT = "Tài khoản EveSystem của {}"
# Bỏ ký tự dễ nhìn nhầm khi gõ lại từ điện thoại.
LETTERS = "abcdefghjkmnpqrstuvwxyz"
DIGITS = "23456789"
# Bộ gửi tin dừng quá lâu thì bấm gửi lại, không để thư cũ tự đi lúc không ai ngờ.
STALE = timedelta(hours=1)
UNSURE = "Đang gửi thì bị ngắt. Xem mục Đã gửi trong hộp thư Gmail trước khi gửi lại"


def temporary_password():
    """Bốn nhóm, khoảng 70 bit, đủ dài để không dò được trong 24 giờ."""
    parts = ["".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3)]
    return "-".join([*parts, "".join(secrets.choice(DIGITS) for _ in range(4))])


def letter(user, password, url, by):
    name = user.first_name or user.get_username()
    return "\n".join(
        [
            f"Chào {name},",
            "",
            f"{by.shown_name} đã tạo tài khoản EveSystem cho bạn.",
            "",
            f"Tên đăng nhập: {user.get_username()}",
            f"Mật khẩu tạm: {password}",
            f"Link kích hoạt: {url}",
            "",
            "Mở link khi đang ở mạng công ty hoặc đã bật VPN. "
            "Link dùng một lần, hết hạn sau 24 giờ.",
            "Lần đầu bạn sẽ đặt mật khẩu mới, cài mã xác thực trên điện thoại.",
            "",
            "Link báo đã dùng mà không phải do bạn thì báo quản trị viên ngay.",
        ]
    )


@transaction.atomic
def send(user, by, with_mfa=False):
    """Tạo thư mới, thư cũ hết dùng được. Tài khoản khoá cho tới khi đặt mật khẩu mới xong."""
    now, password, token = timezone.now(), temporary_password(), Invite.new_token()
    user.set_password(password)
    user.is_active = False
    user.save(update_fields=["password", "is_active"])
    password_changed.send(sender=type(user), user=user)
    Member.objects.filter(user=user).update(activated_at=None)
    if with_mfa:
        forget_mfa(user)
    user.invites.filter(used_at=None).update(expires_at=now, sealed_text="")
    invite = Invite.objects.create(
        user=user,
        by=by,
        token_hash=digest(token),
        to=user.email,
        created_at=now,
        expires_at=now + Invite.LIFE,
    )
    url = f"https://{settings.EVE_HOST}{reverse('kich-hoat', args=[token])}"
    text = letter(user, password, url, by).encode()
    invite.sealed_text = seal(text, f"thu-moi:{invite.pk}", CHANNEL_KEY)
    invite.save(update_fields=["sealed_text"])
    what = " kèm đặt lại MFA" if with_mfa else ""
    record(AuditEvent.Action.UPDATE, f"Gửi thư kích hoạt tài khoản {user}{what}", obj=user)
    return invite


def forget_mfa(user):
    AppDevice.objects.filter(user=user).delete()
    Passkey.objects.filter(user=user).delete()
    user.staticdevice_set.all().delete()


def find(token):
    """Thư mời còn dùng được, không có thì None."""
    invite = Invite.objects.select_related("user").filter(token_hash=digest(token)).first()
    return invite if invite and invite.is_open and not invite.user.is_active else None


@transaction.atomic
def accept(invite, password):
    """Đặt mật khẩu mới, mở tài khoản. Hai người cùng dùng một link thì chỉ người đầu được."""
    now = timezone.now()
    if not Invite.objects.filter(pk=invite.pk, used_at=None).update(used_at=now, sealed_text=""):
        return False
    user = get_user_model().objects.select_for_update().get(pk=invite.user_id)
    user.set_password(password)
    user.is_active = True
    user.save(update_fields=["password", "is_active"])
    Member.objects.filter(user=user).update(activated_at=now)
    return True


def _close(invite, error=""):
    invite.sealed_text, invite.error = "", error[:300]
    invite.sent_at = None if error else timezone.now()
    invite.save(update_fields=["sealed_text", "error", "sent_at"])


def send_waiting():
    """Container gui-tin gọi mỗi lượt."""
    now = timezone.now()
    for invite in Invite.objects.exclude(sealed_text="").order_by("pk"):
        if invite.is_taken:
            _close(invite, UNSURE)
            continue
        if invite.created_at < now - STALE or invite.expires_at <= now:
            _close(invite, "Bộ gửi tin không chạy nên thư chưa đi. Bấm gửi lại")
            continue
        Invite.objects.filter(pk=invite.pk).update(is_taken=True)
        try:
            setup = DeliverySettings.load()
            if not setup.can_mail:
                raise SendError("Chưa khai báo hộp thư Gmail ở Kênh gửi")
            text = unseal(invite.sealed_text, f"thu-moi:{invite.pk}", CHANNEL_KEY).decode()
            user = invite.user
            name = user.first_name or user.get_username()
            senders.send_mail(setup, SUBJECT.format(name), text, to=invite.to)
        except (SendError, SealBroken) as problem:
            _close(invite, str(problem) or "Khoá trong .env đã đổi. Bấm gửi lại")
        else:
            _close(invite)
