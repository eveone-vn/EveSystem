"""Xác minh bằng Face ID, vân tay hoặc Windows Hello (WebAuthn) thay cho mã MFA 6 số.

Khuôn mặt, dấu vân tay không rời khỏi máy. EveSystem chỉ giữ khoá công khai của từng máy.
"""

import json
import time

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    base64url_to_bytes,
    bytes_to_base64url,
    options_to_json_dict,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from core.net import host_is_ip

from .models import Passkey

CHALLENGE = "thu_thach"
CHALLENGE_SECONDS = 5 * 60
MAX_PER_USER = 10
# Dữ liệu trình duyệt gửi lên thường dưới 2 KB, khoá hậu lượng tử có thể tới 8 KB.
MAX_ANSWER = 20_000
COOKIE = "eve_may"
ALREADY = "Máy này đã đăng ký rồi"
EXPIRED = "Lần xác minh đã quá 5 phút hoặc mở ở hai cửa sổ. Bấm nút để làm lại."
REFUSED = "Chưa xác minh được máy này. Thử lại hoặc nhập mã 6 số."


class PasskeyProblem(Exception):
    """is_attack: chữ ký sai, tính là một lần nhập sai. Hết giờ thì không tính."""

    def __init__(self, text, is_attack=False):
        super().__init__(text)
        self.is_attack = is_attack


def usable(user):
    """Trình duyệt chỉ cho dùng khoá ở đúng tên miền đã đăng ký, mở bằng IP thì không dùng được."""
    if host_is_ip():
        return Passkey.objects.none()
    return Passkey.objects.filter(user=user, host=settings.EVE_HOST, confirmed=True)


def _descriptors(passkeys):
    return [PublicKeyCredentialDescriptor(id=bytes(p.credential_id)) for p in passkeys]


def _issue(request, use, user, options):
    request.session[CHALLENGE] = {
        "use": use,
        "user": user.pk,
        "at": time.time(),
        "value": bytes_to_base64url(options.challenge),
    }
    return options_to_json_dict(options)


def _take(request, use, user):
    """Lấy ra là xoá, vì vậy mỗi thử thách chỉ dùng được một lần."""
    state = request.session.pop(CHALLENGE, None)
    if (
        not state
        or (state["use"], state["user"]) != (use, user.pk)
        or time.time() - state["at"] > CHALLENGE_SECONDS
    ):
        raise PasskeyProblem(EXPIRED)
    return base64url_to_bytes(state["value"])


def ask(request, user):
    """Thử thách để máy đã đăng ký ký tên. None: tài khoản chưa có máy nào dùng được."""
    passkeys = usable(user)
    if not passkeys:
        return None
    options = generate_authentication_options(
        rp_id=settings.EVE_HOST,
        allow_credentials=_descriptors(passkeys),
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return _issue(request, "xac-minh", user, options)


@transaction.atomic
def check(request, user, answer):
    """Trả về máy vừa xác minh. Sai thì báo PasskeyProblem."""
    challenge = _take(request, "xac-minh", user)
    try:
        answer = json.loads(answer)
        passkey = (
            usable(user)
            .select_for_update()
            .filter(credential_id=base64url_to_bytes(answer["id"]))
            .first()
        )
        if passkey is None:
            raise PasskeyProblem("Máy này chưa đăng ký hoặc đã bị gỡ. Nhập mã 6 số.")
        result = verify_authentication_response(
            credential=answer,
            expected_challenge=challenge,
            expected_rp_id=settings.EVE_HOST,
            expected_origin=f"https://{settings.EVE_HOST}",
            credential_public_key=bytes(passkey.public_key),
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as error:
        raise PasskeyProblem(REFUSED, is_attack=True) from error
    passkey.sign_count = result.new_sign_count
    passkey.is_synced = result.credential_backed_up
    passkey.last_used_at = timezone.now()
    passkey.save(update_fields=["sign_count", "is_synced", "last_used_at"])
    return passkey


def ask_new(request, user):
    """Thử thách để máy đang mở tạo khoá mới."""
    options = generate_registration_options(
        rp_id=settings.EVE_HOST,
        rp_name="EveSystem",
        # Mã cố định của tài khoản, không để lộ số thứ tự trong cơ sở dữ liệu.
        user_id=salted_hmac("eve.passkey-user", str(user.pk), algorithm="sha256").digest(),
        user_name=user.get_username(),
        exclude_credentials=_descriptors(usable(user)),
        authenticator_selection=AuthenticatorSelectionCriteria(
            # Chỉ nhận phần bảo mật có sẵn trong máy, không nhận khoá cắm ngoài.
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    return _issue(request, "dang-ky", user, options)


def add(request, user, name, answer):
    challenge = _take(request, "dang-ky", user)
    try:
        result = verify_registration_response(
            credential=answer,
            expected_challenge=challenge,
            expected_rp_id=settings.EVE_HOST,
            expected_origin=f"https://{settings.EVE_HOST}",
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as error:
        raise PasskeyProblem("Chưa đăng ký được máy này. Bấm nút để làm lại.") from error
    try:
        with transaction.atomic():
            return Passkey.objects.create(
                user=user,
                name=name,
                host=settings.EVE_HOST,
                credential_id=result.credential_id,
                public_key=result.credential_public_key,
                sign_count=result.sign_count,
                maker=result.aaguid,
                is_synced=result.credential_backed_up,
            )
    except IntegrityError:
        raise PasskeyProblem(ALREADY) from None


def remember(response):
    """Trình duyệt đã dùng được Face ID, vân tay thì lần sau đưa nút đó lên trước ô nhập mã."""
    response.set_cookie(
        COOKIE, "1", max_age=365 * 24 * 3600, secure=True, httponly=True, samesite="Lax"
    )
    return response


def guess_name(user_agent):
    """Tên gợi ý, người dùng sửa lại được."""
    known = [("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Điện thoại Android")]
    known += [("Windows", "Máy tính Windows"), ("Macintosh", "Máy Mac"), ("Linux", "Máy Linux")]
    return next((name for mark, name in known if mark in user_agent), "")
