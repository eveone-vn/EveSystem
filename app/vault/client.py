"""Gọi OpenBao qua HTTP trong mạng riêng của Docker. Chỉ cần vài lệnh nên không thêm thư viện."""

import json
import time
from functools import cache
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen

MOUNT = "eve"
WAIT = 10
# Token sống 10 phút, xin lại sớm hơn một chút.
TOKEN_SECONDS = 8 * 60


class VaultProblem(Exception):
    """Kho chưa sẵn sàng hoặc từ chối. Nội dung chỉ nêu mã lỗi, không có giá trị bí mật."""


class SecretLost(Exception):
    """Cơ sở dữ liệu ghi là có, trong kho lại không có. Thường do khôi phục mà thiếu khoá mở kho."""


class Client:
    def __init__(self, url, role, secret):
        self.url, self.role, self.secret = url, role, secret
        self.token, self.renew_at = "", 0

    def send(self, method, path, body=None, token=""):
        """Trả về mã HTTP, nội dung. body là dict hoặc bytes."""
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        headers = {"X-Vault-Token": token} if token else {}
        request = Request(f"{self.url}/v1/{path}", data=data, headers=headers, method=method)  # noqa: S310
        try:
            with urlopen(request, timeout=WAIT) as answer:  # noqa: S310 (địa chỉ cố định trong cấu hình)
                text = answer.read()
                return answer.status, json.loads(text) if text else {}
        except HTTPError as error:
            return error.code, {}
        except (OSError, HTTPException, ValueError) as error:
            raise VaultProblem(f"Kho mật khẩu không trả lời ({type(error).__name__})") from None

    def _login(self):
        if not self.secret:
            raise VaultProblem("Phần này không có quyền vào kho mật khẩu")
        body = {"role_id": self.role, "secret_id": self.secret}
        status, answer = self.send("POST", "auth/approle/login", body)
        if status != 200:
            raise VaultProblem(f"Kho mật khẩu không nhận tài khoản {self.role} (mã {status})")
        self.token, self.renew_at = answer["auth"]["client_token"], time.monotonic() + TOKEN_SECONDS

    def call(self, method, path, body=None, allow=()):
        """allow: các mã lỗi người gọi tự xử lý."""
        for is_last in (False, True):
            fresh = time.monotonic() >= self.renew_at
            if fresh:
                self._login()
            status, answer = self.send(method, path, body, self.token)
            # Kho vừa được khôi phục thì token cũ mất hiệu lực, xin token mới một lần.
            if status == 403 and not fresh and not is_last:
                self.renew_at = 0
                continue
            break
        if status >= 400 and status not in allow:
            raise VaultProblem(f"Kho mật khẩu từ chối (mã {status})")
        return status, answer

    def put(self, path, value, only_new=False):
        """only_new: đã có người ghi rồi thì giữ nguyên bản của họ, trả về False."""
        body = {"data": {"value": value}}
        if only_new:
            body["options"] = {"cas": 0}
        allow = (400,) if only_new else ()
        status, _ = self.call("POST", f"{MOUNT}/data/{path}", body, allow=allow)
        return status < 400

    def get(self, path):
        """None là kho không có mục này."""
        status, answer = self.call("GET", f"{MOUNT}/data/{path}", allow=(404,))
        return None if status == 404 else answer["data"]["data"]["value"]

    def drop(self, path):
        """Xoá hẳn mọi bản của mục này."""
        self.call("DELETE", f"{MOUNT}/metadata/{path}", allow=(404,))

    # Phiếu lấy mật khẩu: mã ngắn hạn, mỗi phiếu có một ngăn riêng trong kho chỉ chính nó mở được.
    # Huỷ phiếu hoặc hết giờ thì ngăn đó mất theo. Chỉ container cong tạo được phiếu.

    def new_ticket(self, seconds, uses=0):
        """uses: dùng đủ số lần này là kho tự huỷ phiếu. 0 là không giới hạn."""
        life = {"ttl": f"{seconds}s", "explicit_max_ttl": f"{seconds}s", "num_uses": uses}
        _, answer = self.call("POST", "auth/token/create/quyen", life)
        return answer["auth"]["client_token"]

    def ticket_put(self, ticket, path, value):
        status, _ = self.send("POST", f"cubbyhole/{path}", {"value": value}, ticket)
        if status >= 400:
            raise VaultProblem(f"Kho mật khẩu từ chối (mã {status})")

    def ticket_get(self, ticket, path):
        """None là phiếu đã huỷ, đã hết giờ hoặc không có mục này."""
        status, answer = self.send("GET", f"cubbyhole/{path}", token=ticket)
        if status in (403, 404):
            return None
        if status >= 400:
            raise VaultProblem(f"Kho mật khẩu từ chối (mã {status})")
        return answer["data"]["value"]

    def ticket_drop(self, ticket):
        status, _ = self.send("POST", "auth/token/revoke-self", {}, ticket)
        # 403 là phiếu đã hết hiệu lực từ trước.
        if status >= 400 and status != 403:
            raise VaultProblem(f"Kho mật khẩu từ chối (mã {status})")


@cache
def vault():
    from django.conf import settings

    return Client(settings.VAULT_URL, settings.VAULT_ROLE, settings.VAULT_SECRET)
