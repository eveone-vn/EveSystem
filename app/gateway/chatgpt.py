"""Đăng nhập ChatGPT bằng mã ngắn, hỏi bằng gói của anh Trung.

Viết theo cách làm của EveBrain (server/eve/providers/chatgpt_auth.py, giấy phép MIT). Đây là
đường OpenAI làm cho ứng dụng Codex của họ, không phải cách kết nối chính thức cho phần mềm
khác. OpenAI có thể đổi, chặn bất cứ lúc nào. Anh Trung chọn cách này ngày 24/12/2026.
"""

import base64
import itertools
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

from . import responses
from .net import AiError, call, read_json

log = logging.getLogger("eve.cong-ai")

# Mã công khai của Codex CLI, không phải bí mật.
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
# Biến môi trường chỉ dùng khi chạy thử với OpenAI giả.
AUTH = os.environ.get("OPENAI_AUTH_URL", "https://auth.openai.com")
CODE_URL = f"{AUTH}/api/accounts/deviceauth/usercode"
POLL_URL = f"{AUTH}/api/accounts/deviceauth/token"
TOKEN_URL = f"{AUTH}/oauth/token"
CALLBACK = f"{AUTH}/deviceauth/callback"
VERIFY_URL = f"{AUTH}/codex/device"
BACKEND = os.environ.get("CHATGPT_URL", "https://chatgpt.com") + "/backend-api/codex"
# Danh sách model tuỳ theo phiên bản này, thiếu thì OpenAI báo lỗi 400.
CLIENT_VERSION = "0.173.0"
AUTH_CLAIM = "https://api.openai.com/auth"

SESSION = 15 * 60
SHORTEST_WAIT, LONGEST_WAIT = 3, 30
EARLY = 5 * 60
UNKNOWN_LIFE = 60 * 60
USER_CODE = re.compile(r"[A-Z0-9-]{4,32}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
EXPIRED = "Đăng nhập ChatGPT đã hết hiệu lực, kết nối lại"


def claims(token):
    """Đọc phần nội dung của mã, không kiểm chữ ký: mã tới thẳng từ OpenAI qua HTTPS.

    Chỉ để biết gói, mã tài khoản, giờ hết hạn, không dùng để cấp quyền gì.
    """
    try:
        part = token.split(".")[1]
        value = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (AttributeError, IndexError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def tokens_from(answer, old=None):
    old = old or {}
    access, refresh = answer.get("access_token"), answer.get("refresh_token") or old.get("refresh")
    if not (isinstance(access, str) and access and isinstance(refresh, str) and refresh):
        raise AiError("auth", "OpenAI không trả mã đăng nhập")
    about = claims(answer.get("id_token")).get(AUTH_CLAIM)
    about = about if isinstance(about, dict) else {}
    until = claims(access).get("exp")
    if not isinstance(until, int | float) or until <= 0:
        until = time.time() + UNKNOWN_LIFE
    return {
        "access": access,
        "refresh": refresh,
        "until": int(until),
        "account": str(about.get("chatgpt_account_id") or old.get("account") or "")[:100],
        "plan": str(about.get("chatgpt_plan_type") or old.get("plan") or "")[:40],
    }


def _exchange(**fields):
    form = urlencode({"client_id": CLIENT_ID} | fields).encode()
    return call(TOKEN_URL, body=form)


@dataclass
class SignIn:
    device: str
    code: str
    wait: float
    key: bytes = field(repr=False)
    began: float = field(default_factory=time.monotonic)
    state: str = "waiting"
    reason: str = ""
    stop: threading.Event = field(default_factory=threading.Event)


class ChatGPT:
    def __init__(self, vault):
        self.vault = vault
        self.sign_in = None
        self.limited_until, self.used = 0, None
        self.lock = threading.Lock()
        self.refreshing = threading.Lock()

    # Đăng nhập

    def start(self, key):
        """Xin mã ngắn. Lần đăng nhập đang chờ trước đó bị bỏ."""
        answer = call(CODE_URL, body={"client_id": CLIENT_ID})
        if answer.status != 200:
            log.warning("OpenAI không cấp mã đăng nhập, mã %d", answer.status)
            raise AiError("refused", "OpenAI không cấp mã đăng nhập. Thử lại sau ít phút")
        data = read_json(answer)
        device, code = data.get("device_auth_id"), data.get("user_code") or data.get("usercode")
        if not (isinstance(device, str) and 0 < len(device) <= 512) or not (
            isinstance(code, str) and USER_CODE.fullmatch(code.upper())
        ):
            raise AiError("refused", "OpenAI đã đổi cách đăng nhập, EveSystem chưa theo kịp")
        try:
            wait = float(data.get("interval") or 5)
        except (TypeError, ValueError):
            wait = 5
        self.cancel()
        run = SignIn(device, code, min(max(wait, SHORTEST_WAIT), LONGEST_WAIT), key)
        with self.lock:
            self.sign_in = run
        threading.Thread(target=self._wait_for, args=(run,), daemon=True).start()

    def cancel(self):
        with self.lock:
            if self.sign_in:
                self.sign_in.stop.set()
            self.sign_in = None

    def _wait_for(self, run):
        while not run.stop.wait(run.wait):
            if time.monotonic() - run.began > SESSION:
                run.state, run.reason = "ended", "Mã đã quá 15 phút, bấm Kết nối lại"
                return
            try:
                if self._poll(run):
                    return
            except AiError as problem:
                if problem.kind != "down":
                    run.state, run.reason = "ended", problem.text
                    return

    def _poll(self, run):
        """Hỏi OpenAI một lần. True khi đã đăng nhập xong."""
        answer = call(POLL_URL, body={"device_auth_id": run.device, "user_code": run.code})
        if answer.status in (403, 404) or answer.status >= 500:
            answer.close()
            return False
        if answer.status != 200:
            raise AiError("refused", "OpenAI từ chối đăng nhập")
        data = read_json(answer)
        code, verifier = data.get("authorization_code"), data.get("code_verifier")
        if not isinstance(code, str) or not isinstance(verifier, str):
            return False
        answer = _exchange(
            grant_type="authorization_code",
            code=code,
            redirect_uri=CALLBACK,
            code_verifier=verifier,
        )
        if answer.status != 200:
            raise AiError("refused", "OpenAI từ chối đăng nhập")
        tokens = tokens_from(read_json(answer))
        with self.lock:
            # Anh đã bấm Huỷ trong lúc chờ OpenAI thì bỏ mã vừa nhận.
            if self.sign_in is not run:
                return True
            self.vault.change(run.key, chatgpt=tokens)
            self.limited_until, self.used = 0, None
            self.sign_in = None
        log.info("Đã kết nối ChatGPT")
        return True

    def disconnect(self, key):
        self.cancel()
        with self.refreshing:
            self.vault.change(key, chatgpt=None)
        self.limited_until = 0

    def state(self, key):
        run = self.sign_in
        if run and run.state == "waiting":
            left = int(SESSION - (time.monotonic() - run.began))
            return {"state": "waiting", "code": run.code, "link": VERIFY_URL, "left": max(left, 0)}
        tokens = self.vault.load(key).get("chatgpt")
        if not tokens:
            return {"state": "off", "reason": run.reason if run else ""}
        if tokens.get("dead"):
            return {"state": "refused", "reason": EXPIRED}
        until = self.limited_until if self.limited_until > time.time() else 0
        return {"state": "on", "plan": tokens["plan"], "limited_until": until, "used": self.used}

    # Dùng

    def _tokens(self, key, spent=""):
        """Mã còn hạn, tự làm mới khi cần. spent: mã vừa bị từ chối.

        Mã làm mới chỉ dùng được một lần, nên hai yêu cầu cùng lúc phải xếp hàng.
        """
        with self.refreshing:
            tokens = self.vault.load(key).get("chatgpt")
            if not tokens:
                raise AiError("auth", "Chưa kết nối ChatGPT")
            if tokens.get("dead"):
                raise AiError("auth", EXPIRED)
            if tokens["access"] != spent and tokens["until"] - EARLY > time.time():
                return tokens
            answer = _exchange(grant_type="refresh_token", refresh_token=tokens["refresh"])
            if answer.status >= 500:
                raise AiError("down", f"OpenAI đang lỗi, mã {answer.status}")
            if answer.status != 200:
                log.warning("OpenAI không làm mới đăng nhập, mã %d", answer.status)
                self.vault.change(key, chatgpt=tokens | {"dead": True})
                raise AiError("auth", EXPIRED)
            tokens = tokens_from(read_json(answer), tokens)
            self.vault.change(key, chatgpt=tokens)
            return tokens

    def _headers(self, tokens):
        headers = {
            "Authorization": f"Bearer {tokens['access']}",
            "OpenAI-Beta": "responses=experimental",
            "originator": "codex_cli_rs",
        }
        if tokens["account"]:
            headers["chatgpt-account-id"] = tokens["account"]
        return headers

    def _twice(self, key, use):
        """Bị từ chối mã thì làm mới rồi thử thêm đúng một lần."""
        tokens = self._tokens(key)
        try:
            return use(self._headers(tokens))
        except AiError as problem:
            if problem.kind != "auth":
                raise
        return use(self._headers(self._tokens(key, spent=tokens["access"])))

    def models(self, key):
        def ask(headers):
            answer = call(f"{BACKEND}/models?client_version={CLIENT_VERSION}", headers)
            if answer.status != 200:
                raise responses.failure(answer)
            return read_json(answer)

        rows = self._twice(key, ask).get("models")
        rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
        rows = [row for row in rows if row.get("visibility", "list") == "list"]
        rows.sort(key=lambda r: r["priority"] if isinstance(r.get("priority"), int) else 10**6)
        names = [str(row.get("slug") or row.get("id") or "") for row in rows]
        return list(dict.fromkeys(name for name in names if MODEL.fullmatch(name)))

    def ask(self, key, question):
        def begin(headers):
            answer = responses.stream(f"{BACKEND}/responses", headers, question)
            # Lấy mẩu đầu tiên ngay, để lỗi 401 còn kịp thử lại.
            return next(answer), answer

        try:
            first, rest = self._twice(key, begin)
            for piece in itertools.chain([first], rest):
                self.used = piece.get("done", {}).get("used", self.used)
                yield piece
        except AiError as problem:
            if problem.kind == "limit":
                self.limited_until = problem.until or 0
                self.used = 100
            raise
        self.limited_until = 0
