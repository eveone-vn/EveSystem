"""Kết nối Google Drive bằng mã ngắn: nhập mã ở google.com/device trên máy nào cũng được.

Chỉ xin quyền drive.file: EveSystem chỉ thấy, chỉ sửa được file do chính nó tạo.
"""

import json
from dataclasses import dataclass
from datetime import timedelta
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from django.utils import timezone

from .rclone import CopyProblem

URL = "https://oauth2.googleapis.com"
SCOPE = "https://www.googleapis.com/auth/drive.file"
GRANT = "urn:ietf:params:oauth:grant-type:device_code"
TIMEOUT = 20
WRONG = {
    "invalid_client": "Google không nhận Client ID, Client secret này. Loại ứng dụng phải là "
    "TVs and Limited Input devices",
    "unauthorized_client": "Client ID này không cho đăng nhập bằng mã. Loại ứng dụng phải là "
    "TVs and Limited Input devices",
    "invalid_scope": "Client ID này không xin được quyền drive.file",
    "access_denied": "Đã bấm từ chối trên trang của Google",
    "expired_token": "Mã đã hết hạn, bấm Kết nối lại để lấy mã mới",
}


class GoogleRefused(CopyProblem):
    pass


@dataclass
class Asking:
    """Mã đang chờ nhập. device_code chỉ nằm trong bộ nhớ của container."""

    device_code: str
    user_code: str
    url: str
    until: object
    every: int


def _post(path, **values):
    request = Request(f"{URL}/{path}", data=urlencode(values).encode())  # noqa: S310 (địa chỉ cố định)
    try:
        with urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310
            return json.loads(answer.read(100_000))
    except HTTPError as error:
        try:
            answer = json.loads(error.read(10_000))
        except ValueError:
            answer = {}
        return answer if isinstance(answer, dict) and "error" in answer else {"error": "la"}
    except (OSError, HTTPException, ValueError):
        raise CopyProblem("Không tới được Google. Kiểm tra VM có ra Internet không") from None


def _check(answer):
    if error := answer.get("error"):
        raise GoogleRefused(WRONG.get(error, f"Google từ chối ({str(error)[:60]})"))
    return answer


def ask(client_id):
    answer = _check(_post("device/code", client_id=client_id, scope=SCOPE))
    url = str(answer.get("verification_url", ""))
    # Địa chỉ này hiện thành đường dẫn bấm được nên chỉ nhận trang của Google.
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in (
        "www.google.com",
        "google.com",
    ):
        url = "https://www.google.com/device"
    return Asking(
        answer["device_code"],
        str(answer["user_code"])[:40],
        url,
        timezone.now() + timedelta(seconds=int(answer["expires_in"])),
        max(int(answer.get("interval", 5)), 1),
    )


def poll(asking, client_id, secret):
    """Mã kết nối dạng rclone đọc được, None là chưa ai nhập mã."""
    answer = _post(
        "token",
        client_id=client_id,
        client_secret=secret,
        device_code=asking.device_code,
        grant_type=GRANT,
    )
    if answer.get("error") == "slow_down":
        asking.every += 5
        return None
    if answer.get("error") == "authorization_pending":
        return None
    _check(answer)
    if not answer.get("refresh_token"):
        raise GoogleRefused("Google không trả mã dùng lâu dài, bấm Kết nối lại")
    # Để hạn ở quá khứ, rclone tự xin mã mới ở lần chạy đầu tiên.
    return json.dumps(
        {
            "access_token": answer["access_token"],
            "refresh_token": answer["refresh_token"],
            "token_type": "Bearer",
            "expiry": "2000-01-01T00:00:00Z",
        }
    )


def revoke(token):
    """Ngắt kết nối thì báo Google huỷ mã. Không báo được cũng không sao, mã đã xoá khỏi kho."""
    try:
        _post("revoke", token=json.loads(token)["refresh_token"])
    except (CopyProblem, ValueError, KeyError):
        pass
