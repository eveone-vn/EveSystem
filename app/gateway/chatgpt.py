"""Đăng nhập ChatGPT bằng mã ngắn hoặc qua trình duyệt, hỏi bằng gói của anh Trung.

Viết theo cách làm của EveBrain (server/eve/providers/chatgpt_auth.py, giấy phép MIT). Đây là
đường OpenAI làm cho ứng dụng Codex của họ, không phải cách kết nối chính thức cho phần mềm
khác. OpenAI có thể đổi, chặn bất cứ lúc nào. Anh Trung chọn cách này ngày 24/12/2026.
"""

import base64
import hashlib
import itertools
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urlsplit

from . import effort, errors, responses
from .net import MODEL, AiError, call, read_json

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
# Cách qua trình duyệt: OpenAI chuyển về địa chỉ này trên máy đang đăng nhập. Không có gì chạy ở đó
# nên trang báo không mở được, anh chép cả địa chỉ dán vào EveSystem.
HOME = "http://localhost:1455/auth/callback"
SCOPE = "openid profile email offline_access api.connectors.read api.connectors.invoke"
LONGEST_PASTE = 4096
BACKEND = os.environ.get("CHATGPT_URL", "https://chatgpt.com") + "/backend-api/codex"
# Danh sách model tuỳ theo phiên bản này, thiếu thì OpenAI báo lỗi 400.
CLIENT_VERSION = "0.173.0"
AUTH_CLAIM = "https://api.openai.com/auth"

SESSION = 15 * 60
SHORTEST_WAIT, LONGEST_WAIT = 3, 30
EARLY = 5 * 60
UNKNOWN_LIFE = 60 * 60
USER_CODE = re.compile(r"[A-Z0-9-]{4,32}")
PASTED_CODE = re.compile(r"[A-Za-z0-9._~-]{8,2048}")
TOO_LATE = "Đã quá 15 phút, bấm Kết nối lại"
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
    person = claims(answer.get("id_token"))
    about = person.get(AUTH_CLAIM)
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
        "email": str(person.get("email") or old.get("email") or "")[:200],
    }


def _exchange(**fields):
    form = urlencode({"client_id": CLIENT_ID} | fields).encode()
    return call(TOKEN_URL, body=form)


def _code_in(pasted, state):
    """Mã trong địa chỉ anh dán. None: dán chưa đúng, thử lại được. Rỗng: OpenAI đã từ chối."""
    if not pasted or any(letter.isspace() for letter in pasted):
        return None
    if pasted.startswith(("http://", "https://")):
        try:
            sent = parse_qs(urlsplit(pasted).query)
        except ValueError:
            return None
        # Chỉ địa chỉ của đúng lần đăng nhập này mới dùng được.
        if not secrets.compare_digest(sent.get("state", [""])[0].encode(), state.encode()):
            return None
        if sent.get("error"):
            return ""
        pasted = sent.get("code", [""])[0]
    return pasted if PASTED_CODE.fullmatch(pasted) else None


@dataclass
class SignIn:
    # Tên chỗ lưu trong ổ của cổng AI, xem place trong server.py.
    place: str
    key: bytes = field(repr=False)
    how: str = "code"
    code: str = ""
    link: str = VERIFY_URL
    device: str = field(default="", repr=False)
    wait: float = 5
    # Hai chuỗi của cách qua trình duyệt.
    mark: str = field(default="", repr=False)
    verifier: str = field(default="", repr=False)
    began: float = field(default_factory=time.monotonic)
    state: str = "waiting"
    reason: str = ""
    stop: threading.Event = field(default_factory=threading.Event)

    def told(self):
        """Phần hiện ra trang web."""
        left = max(int(SESSION - (time.monotonic() - self.began)), 0)
        if self.how == "browser" and not left:
            self.state, self.reason = "ended", TOO_LATE
        if self.state != "waiting":
            return {"state": self.state, "how": self.how, "reason": self.reason}
        shown = {"state": "waiting", "how": self.how, "link": self.link, "left": left}
        return shown | ({"code": self.code} if self.code else {})


class ChatGPT:
    """Nhiều tài khoản, mỗi tài khoản một chỗ lưu. Mỗi lúc chỉ có một lần đăng nhập đang chờ."""

    def __init__(self, vault):
        self.vault = vault
        self.sign_in = None
        # {chỗ lưu: {"until": giờ dùng lại được, "used": phần trăm hạn mức đã dùng}}
        self.quota = {}
        self.lock = threading.Lock()
        self.refreshing = threading.Lock()

    # Đăng nhập

    def _begin(self, run):
        self.cancel()
        with self.lock:
            self.sign_in = run

    def start(self, key, place):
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
        wait = min(max(wait, SHORTEST_WAIT), LONGEST_WAIT)
        run = SignIn(place, key, code=code, device=device, wait=wait)
        self._begin(run)
        threading.Thread(target=self._wait_for, args=(run,), daemon=True).start()

    def start_browser(self, key, place):
        """Đăng nhập ngay trên trình duyệt, dùng khi tài khoản không bật được cách mã ngắn."""
        verifier, mark = secrets.token_urlsafe(64), secrets.token_urlsafe(32)
        digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        wanted = {
            "response_type": "code",
            "client_id": CLIENT_ID,
            "redirect_uri": HOME,
            "scope": SCOPE,
            "code_challenge": digest.decode().rstrip("="),
            "code_challenge_method": "S256",
            "id_token_add_organizations": "true",
            "codex_cli_simplified_flow": "true",
            "state": mark,
            "originator": "codex_cli_rs",
        }
        link = f"{AUTH}/oauth/authorize?{urlencode(wanted)}"
        self._begin(SignIn(place, key, "browser", link=link, mark=mark, verifier=verifier))

    def finish(self, pasted):
        """Nhận địa chỉ anh dán. Dán sai thì vẫn chờ dán lại."""
        run = self.sign_in
        if not run or run.how != "browser" or run.told()["state"] != "waiting":
            raise AiError("refused", "Lần đăng nhập này đã hết, bấm Kết nối để lấy link mới")
        code = _code_in(pasted.strip()[:LONGEST_PASTE], run.mark)
        if code is None:
            raise AiError(
                "refused", "Chép cả địa chỉ trên thanh địa chỉ sau khi đăng nhập xong rồi dán lại"
            )
        if not code:
            run.state, run.reason = "ended", "OpenAI từ chối đăng nhập"
            raise AiError("refused", run.reason)
        try:
            self._take(run, code, HOME, run.verifier)
        except AiError as problem:
            if problem.kind != "down":
                run.state, run.reason = "ended", problem.text
            raise

    def cancel(self):
        with self.lock:
            if self.sign_in:
                self.sign_in.stop.set()
            self.sign_in = None

    def _wait_for(self, run):
        while not run.stop.wait(run.wait):
            if time.monotonic() - run.began > SESSION:
                run.state, run.reason = "ended", TOO_LATE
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
        self._take(run, code, CALLBACK, verifier)
        return True

    def _take(self, run, code, back, verifier):
        answer = _exchange(
            grant_type="authorization_code",
            code=code,
            redirect_uri=back,
            code_verifier=verifier,
        )
        if answer.status != 200:
            raise AiError("refused", "OpenAI từ chối đăng nhập")
        tokens = tokens_from(read_json(answer))
        with self.lock:
            # Anh đã bấm Huỷ trong lúc chờ OpenAI thì bỏ mã vừa nhận.
            if self.sign_in is not run:
                return
            self.vault.change(run.key, **{run.place: tokens})
            self.quota.pop(run.place, None)
            self.sign_in = None
        log.info("Đã kết nối ChatGPT")

    def disconnect(self, key, place):
        if self.sign_in and self.sign_in.place == place:
            self.cancel()
        with self.refreshing:
            self.vault.change(key, **{place: None})
        self.quota.pop(place, None)

    def about(self, place, tokens):
        """Một tài khoản đã kết nối, không kèm mã đăng nhập."""
        if tokens.get("dead"):
            return {"state": "refused", "reason": EXPIRED, "email": tokens.get("email", "")}
        quota = self.quota.get(place, {})
        until = quota.get("until", 0)
        return {
            "state": "on",
            "plan": tokens["plan"],
            "email": tokens.get("email", ""),
            "limited_until": until if until > time.time() else 0,
            "used": quota.get("used"),
        }

    # Dùng

    def _tokens(self, key, place, spent=""):
        """Mã còn hạn, tự làm mới khi cần. spent: mã vừa bị từ chối.

        Mã làm mới chỉ dùng được một lần, nên hai yêu cầu cùng lúc phải xếp hàng.
        """
        with self.refreshing:
            tokens = self.vault.load(key).get(place)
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
                self.vault.change(key, **{place: tokens | {"dead": True}})
                raise AiError("auth", EXPIRED)
            tokens = tokens_from(read_json(answer), tokens)
            self.vault.change(key, **{place: tokens})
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

    def _twice(self, key, place, use):
        """Bị từ chối mã thì làm mới rồi thử thêm đúng một lần."""
        tokens = self._tokens(key, place)
        try:
            return use(self._headers(tokens))
        except AiError as problem:
            if problem.kind != "auth":
                raise
        return use(self._headers(self._tokens(key, place, spent=tokens["access"])))

    def models(self, key, place):
        def ask(headers):
            answer = call(f"{BACKEND}/models?client_version={CLIENT_VERSION}", headers)
            if answer.status != 200:
                raise errors.of(answer, responses.WHO)
            return read_json(answer)

        rows = self._twice(key, place, ask).get("models")
        rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
        rows = [row for row in rows if row.get("visibility", "list") == "list"]
        rows.sort(key=lambda r: r["priority"] if isinstance(r.get("priority"), int) else 10**6)
        names = [str(row.get("slug") or row.get("id") or "") for row in rows]
        return list(dict.fromkeys(name for name in names if MODEL.fullmatch(name)))

    def ask(self, key, place, question):
        wanted = effort.chatgpt(question["model"], question.get("effort"))
        more = {"reasoning": {"effort": wanted}} if wanted else None

        def begin(headers):
            answer = responses.stream(f"{BACKEND}/responses", headers, question, more)
            # Lấy mẩu đầu tiên ngay, để lỗi 401 còn kịp thử lại.
            return next(answer), answer

        used = self.quota.get(place, {}).get("used")
        try:
            first, rest = self._twice(key, place, begin)
            for piece in itertools.chain([first], rest):
                used = piece.get("done", {}).get("used", used)
                yield piece
        except AiError as problem:
            if problem.kind == "limit":
                self.quota[place] = {"until": problem.until or 0, "used": 100}
            raise
        self.quota[place] = {"until": 0, "used": used}
