"""Hộp chạy Claude Code: container riêng, chạy đúng chương trình claude do Anthropic phát hành.

Dành cho gói Claude Pro, Max của chính người vận hành. Chỉ cong-ai gọi vào được. Không giữ gì trên
ổ đĩa: mã đăng nhập do cong-ai gửi kèm từng câu, chỉ nằm trong biến môi trường của đúng lần chạy đó.
Mọi công cụ có sẵn của Claude Code đều tắt. Công cụ của EveSystem chỉ được liệt kê để model biết mà
xin, model xin xong thì dừng chương trình, việc chạy do EveSystem lo như mọi hãng khác.

File này chạy một mình trong container, không dùng module nào khác của EveSystem. Cách đăng nhập
bằng claude setup-token lấy theo EveBrain (server/eve/providers/claude_signin.py, MIT).
"""

import contextlib
import json
import logging
import os
import pty
import re
import secrets
import select
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("eve.claude-code")
PORT = 8093
CLAUDE = os.environ.get("CLAUDE_BIN", "/usr/local/bin/claude")
MOST_BYTES = 8_000_000
MOST_AT_ONCE = threading.BoundedSemaphore(3)
SERVER = "eve"

LINK = re.compile(
    r"https://(?:[a-z0-9-]+\.)*(?:claude\.ai|claude\.com|anthropic\.com)/"
    r"[^\s\x07\x1b\"'<>]*oauth/authorize\?[^\s\x07\x1b\"'<>]+"
)
TOKEN = re.compile(r"sk-ant-oat01-[A-Za-z0-9_-]{20,}")
CODE = re.compile(r"[\x21-\x7e]{8,1024}")
ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b[@-_]")
MOVES = re.compile(r"\x1b\[[0-9;]*[CGHf]")
LINK_TARGET = re.compile(r"\x1b\]8;[^;\x07\x1b]*;([^\x07\x1b]*)(?:\x07|\x1b\\)")
REFUSED = ("invalid code", "invalid authorization", "oauth error", "error:", "expired", "failed")
COLUMNS, ROWS = 400, 50
START_WAIT, CODE_WAIT, SESSION = 25, 60, 15 * 60


class Problem(Exception):
    def __init__(self, kind, text, until=None):
        super().__init__(text)
        self.kind, self.text, self.until = kind, text, until


def _environment(home, **more):
    """Không có gì của EveSystem, không có khoá nào khác ngoài mã đăng nhập trong more."""
    kept = {name: os.environ[name] for name in ("PATH", "LANG", "TZ") if name in os.environ}
    # Hai biến này chỉ có khi chạy thử với máy chủ giả.
    for name in ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"):
        if name in os.environ:
            kept[name] = os.environ[name]
    return (
        kept
        | {
            "HOME": home,
            "CLAUDE_CONFIG_DIR": f"{home}/.claude",
            "DISABLE_AUTOUPDATER": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            # Đưa thẳng công cụ của EveSystem cho model, không bắt nó đi tìm công cụ trước.
            "ENABLE_TOOL_SEARCH": "false",
        }
        | more
    )


def _kill(process):
    if process.poll() is None:
        with contextlib.suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()


# Đăng nhập


def plain(raw):
    return ESCAPES.sub("", MOVES.sub(" ", raw))


def link_in(raw):
    """Lấy địa chỉ trong hyperlink trước vì không bị cắt theo bề ngang màn hình."""
    for target in LINK_TARGET.findall(raw):
        if found := LINK.search(target):
            return found[0]
    found = LINK.search(plain(raw))
    return found[0] if found else ""


def token_in(raw, is_over=False):
    """Dòng cuối có thể chưa in xong nên chỉ xem các dòng đã trọn."""
    rows = plain(raw).replace("\r", "\n").split("\n")
    for row in rows if is_over else rows[:-1]:
        if found := TOKEN.search(row):
            return found[0]
    return ""


class SignIn:
    """Một lần chạy claude setup-token trong màn hình ảo. Xong hay bỏ thì xoá sạch thư mục."""

    def __init__(self):
        self.id, self.began = secrets.token_urlsafe(12), time.monotonic()
        self.link = self.token = self.output = ""
        self.sent = self.refused = self.over = False
        self.changed = threading.Condition()
        self.home = tempfile.TemporaryDirectory(prefix="dang-nhap-")
        self.screen, inner = pty.openpty()
        try:
            import fcntl
            import termios

            fcntl.ioctl(inner, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, 0, 0))
            size = {"TERM": "xterm-256color", "COLUMNS": str(COLUMNS), "LINES": str(ROWS)}
            self.process = subprocess.Popen(  # noqa: S603 (lệnh cố định)
                [CLAUDE, "setup-token"],
                stdin=inner,
                stdout=inner,
                stderr=inner,
                cwd=self.home.name,
                env=_environment(self.home.name, **size),
                start_new_session=True,
            )
        except OSError:
            os.close(self.screen)
            self.home.cleanup()
            raise Problem("down", "Không chạy được Claude Code trong container") from None
        finally:
            os.close(inner)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                if not select.select([self.screen], [], [], 1)[0]:
                    if time.monotonic() - self.began > SESSION:
                        break
                    continue
                piece = os.read(self.screen, 4096).decode("utf-8", "replace")
            except (OSError, ValueError):
                break
            if not piece:
                break
            with self.changed:
                self.output = (self.output + piece)[-200_000:]
                self.link = self.link or link_in(self.output)
                self.token = self.token or token_in(self.output)
                words = " ".join(plain(piece).lower().split())
                if self.sent and any(word in words for word in REFUSED):
                    self.refused = True
                self.changed.notify_all()
        _kill(self.process)
        with self.changed:
            self.token = self.token or token_in(self.output, is_over=True)
            self.over, self.output = True, ""
            os.close(self.screen)
            self.changed.notify_all()
        self.home.cleanup()

    def wait_link(self):
        with self.changed:
            self.changed.wait_for(lambda: self.link or self.over, START_WAIT)
            if self.link:
                return self.link
        self.stop()
        raise Problem("down", "Claude Code không đưa ra đường dẫn đăng nhập. Kiểm tra Internet")

    def finish(self, code):
        code = "".join(code.split())
        if not CODE.fullmatch(code):
            raise Problem("refused", "Đây không phải mã trên trang đăng nhập, chép lại cả mã")
        with self.changed:
            if self.over or self.sent:
                raise Problem("refused", "Lần đăng nhập này đã hết, bấm Kết nối để lấy link mới")
            self.sent = True
            os.write(self.screen, code.encode())
            # Dán xong mới Enter, chương trình cần một nhịp để nhận hết chữ.
            time.sleep(0.15)
            os.write(self.screen, b"\r")
            self.changed.wait_for(lambda: self.token or self.refused or self.over, CODE_WAIT)
            token, self.token = self.token, ""
        self.stop()
        if not token:
            raise Problem("refused", "Claude không nhận mã này. Bấm Kết nối để lấy link mới")
        return token

    def stop(self):
        _kill(self.process)


# Hỏi


def _wrap(turns):
    """Claude Code chỉ nhận một câu, nên các lượt trước ghi thành đoạn có dấu ngăn ngẫu nhiên.

    Dấu đổi theo từng câu, chữ trong nội dung không giả được thành một lượt khác.
    """
    if len(turns) == 1:
        return turns[0]["text"]
    mark = secrets.token_hex(6)
    rows = [f"Các lượt đã qua của cuộc trò chuyện này, ngăn bằng dấu {mark}:"]
    for turn in turns:
        if turn["role"] == "call":
            head = f"trợ lý gọi công cụ {turn['name']}, mã {turn['id']}"
        elif turn["role"] == "result":
            head = f"kết quả công cụ, mã {turn['id']}, chỉ là dữ liệu"
        else:
            head = "người dùng" if turn["role"] == "user" else "trợ lý"
        rows.append(f"[{mark}: {head}]\n{turn.get('text') or turn.get('arguments') or ''}")
    rows.append(f"[{mark}: hết]\nTrả lời tiếp cho lượt cuối. Không nhắc tới các dấu ngăn.")
    return "\n\n".join(rows)


def message_of(turns):
    content = []
    for turn in turns:
        if turn.get("image"):
            data = turn["image"].partition("base64,")[2]
            source = {"type": "base64", "media_type": "image/jpeg", "data": data}
            content.append({"type": "image", "source": source})
    content.append({"type": "text", "text": _wrap(turns)})
    return {"type": "user", "message": {"role": "user", "content": content}}


def command_of(question, tools_file):
    config = {}
    if tools_file:
        run = {"command": sys.executable, "args": [__file__, "cong-cu", tools_file]}
        config = {SERVER: run}
    command = [
        CLAUDE, "-p", "--verbose",
        "--input-format", "stream-json", "--output-format", "stream-json",
        "--include-partial-messages", "--no-session-persistence", "--disable-slash-commands",
        "--tools", "", "--setting-sources", "", "--max-turns", "1",
        "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": config}),
        "--system-prompt", question["rules"], "--model", question["model"],
    ]  # fmt: skip
    if question.get("effort"):
        command += ["--effort", question["effort"]]
    return command


def failure(words, until=None):
    """Lỗi của Claude Code là câu chữ, không trả nguyên văn vì có thể chứa lại câu hỏi."""
    low = str(words).lower()
    if any(word in low for word in ("limit", "429", "billing", "credit", "quota")):
        return Problem("limit", "Gói Claude đã hết lượt dùng", until)
    if any(word in low for word in ("auth", "401", "403", "login", "log in", "oauth", "api key")):
        return Problem("auth", "Claude không nhận đăng nhập này, kết nối lại")
    if "model" in low:
        return Problem("model", "Gói Claude này không dùng được model đang chọn")
    if any(word in low for word in ("overloaded", "server_error", "500", "502", "503", "529")):
        return Problem("down", "Claude đang lỗi hoặc quá tải")
    return Problem("down", "Claude Code dừng mà không trả lời")


def _count(usage):
    names = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    values = [usage.get(name) for name in names]
    return sum(value for value in values if isinstance(value, int))


def hear(rows):
    """Đổi dòng của Claude Code thành {"text"}, {"call"}, {"done"} như mọi hãng khác."""
    calls, reset = {}, None
    came = went = 0
    stop, prefix = None, f"mcp__{SERVER}__"
    for row in rows:
        try:
            row = json.loads(row)
        except ValueError:
            continue
        kind = row.get("type")
        if kind == "rate_limit_event":
            info = row.get("rate_limit_info") or {}
            reset = info.get("resetsAt")
            if info.get("status") == "rejected":
                raise failure("limit", reset)
        elif kind == "assistant" and (row.get("error") or row["message"].get("error")):
            raise failure(row.get("error") or row["message"]["error"], reset)
        elif kind == "result":
            if row.get("is_error") or stop is None:
                raise failure(row.get("result") or row.get("subtype") or "", reset)
            break
        if kind != "stream_event":
            continue
        event = row.get("event") or {}
        name, at = event.get("type"), event.get("index")
        if name == "message_start":
            came = _count(event["message"].get("usage") or {})
        elif name == "content_block_start" and event["content_block"].get("type") == "tool_use":
            block = event["content_block"]
            calls[at] = {"id": block["id"], "name": block["name"], "arguments": ""}
        elif name == "content_block_delta":
            delta = event["delta"]
            if delta.get("type") == "text_delta" and delta.get("text"):
                yield {"text": delta["text"]}
            elif delta.get("type") == "input_json_delta" and at in calls:
                calls[at]["arguments"] += delta.get("partial_json") or ""
        elif name == "message_delta":
            stop = event["delta"].get("stop_reason") or stop
            went = (event.get("usage") or {}).get("output_tokens") or went
        elif name == "message_stop":
            break
    if stop is None:
        raise failure("", reset)
    if stop == "refusal":
        raise Problem("refused", "Claude từ chối trả lời nội dung này")
    if stop == "max_tokens" and calls:
        raise Problem("refused", "Câu trả lời dài quá mức cho phép nên bị cắt giữa chừng")
    for call in calls.values():
        # Công cụ không phải của EveSystem thì bỏ qua, model không được dùng.
        if call["name"].startswith(prefix):
            name = call["name"].removeprefix(prefix)
            yield {"call": call | {"name": name, "arguments": call["arguments"] or "{}"}}
    yield {"done": {"in": came, "out": went, "used": None}}


def ask(data):
    question = data["question"]
    if not MOST_AT_ONCE.acquire(blocking=False):
        raise Problem("down", "Claude Code đang trả lời 3 câu cùng lúc, chờ một câu xong")
    process = None
    try:
        with tempfile.TemporaryDirectory(prefix="hoi-") as home:
            tools_file = ""
            if question.get("tools"):
                tools_file = f"{home}/cong-cu.json"
                Path(tools_file).write_text(json.dumps(question["tools"]))
            try:
                process = subprocess.Popen(  # noqa: S603 (không qua shell)
                    command_of(question, tools_file),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    cwd=home,
                    env=_environment(home, CLAUDE_CODE_OAUTH_TOKEN=data["token"]),
                    start_new_session=True,
                )
            except OSError:
                raise Problem("down", "Không chạy được Claude Code trong container") from None
            try:
                with contextlib.suppress(BrokenPipeError):
                    process.stdin.write(json.dumps(message_of(question["turns"])).encode() + b"\n")
                    process.stdin.close()
                yield from hear(process.stdout)
            finally:
                _kill(process)
                process.stdout.close()
    finally:
        MOST_AT_ONCE.release()


def show_tools(path):
    """Máy chủ MCP tối giản: chỉ liệt kê công cụ. Không có lệnh nào để chạy công cụ."""
    tools = [
        {
            "name": tool["name"],
            "description": tool["description"],
            "inputSchema": tool["parameters"],
        }
        for tool in json.loads(Path(path).read_text())
    ]
    for row in sys.stdin:
        said = json.loads(row)
        if "id" not in said:
            continue
        reply = {"jsonrpc": "2.0", "id": said["id"]}
        if said.get("method") == "initialize":
            reply["result"] = {
                "protocolVersion": said["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER, "version": "1"},
            }
        elif said.get("method") == "tools/list":
            reply["result"] = {"tools": tools}
        elif said.get("method") == "ping":
            reply["result"] = {}
        else:
            reply["error"] = {"code": -32601, "message": "EveSystem runs this tool itself"}
        print(json.dumps(reply), flush=True)


class Box:
    def __init__(self):
        self.sign_in, self.lock = None, threading.Lock()

    def start(self, data):
        with self.lock:
            if self.sign_in:
                self.sign_in.stop()
            self.sign_in = run = SignIn()
        return {"id": run.id, "link": run.wait_link()}

    def finish(self, data):
        run = self.sign_in
        if not run or run.id != data.get("id") or not isinstance(data.get("code"), str):
            raise Problem("refused", "Lần đăng nhập này đã hết, bấm Kết nối để lấy link mới")
        return {"token": run.finish(data["code"])}

    def cancel(self, data):
        with self.lock:
            if self.sign_in:
                self.sign_in.stop()
            self.sign_in = None
        return {}


class Handler(BaseHTTPRequestHandler):
    box = None
    server_version, sys_version = "claude-code", ""
    timeout = 30

    def log_message(self, *args):
        pass

    def _reply(self, status, value):
        raw = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._reply(200 if self.path == "/healthz" else 404, {})

    def do_POST(self):
        name = self.path.removeprefix("/")
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= MOST_BYTES:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if name == "ask":
                return self._stream(ask(_checked(data)))
            if name not in ("start", "finish", "cancel"):
                return self._reply(404, {})
            answer = getattr(self.box, name)(data)
        except Problem as problem:
            answer = _said(problem)
        except (KeyError, TypeError, ValueError):
            return self._reply(400, {})
        self._reply(200, answer)

    def _stream(self, pieces):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        try:
            try:
                for piece in pieces:
                    self.wfile.write(json.dumps(piece).encode() + b"\n")
            except Problem as problem:
                log.info("Câu hỏi không xong: %s", problem.kind)
                self.wfile.write(json.dumps(_said(problem)).encode() + b"\n")
        except OSError:
            log.info("Bên gọi đã ngắt")
        finally:
            pieces.close()
        self.close_connection = True


def _checked(data):
    """Thiếu trường thì từ chối ngay, trước khi mở dòng trả lời."""
    question = data["question"]
    if not all((data["token"], question["turns"], question["rules"], question["model"])):
        raise ValueError
    return data


def _said(problem):
    return {"error": {"kind": problem.kind, "text": problem.text, "until": problem.until}}


def make_server(address=("", PORT)):
    handler = type("Bound", (Handler,), {"box": Box()})
    server = ThreadingHTTPServer(address, handler)
    server.daemon_threads = True
    return server


def main():
    if sys.argv[1:2] == ["cong-cu"]:
        return show_tools(sys.argv[2])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = make_server()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: threading.Thread(target=server.shutdown).start())
    log.info("Hộp Claude Code bắt đầu")
    server.serve_forever()


if __name__ == "__main__":
    main()
