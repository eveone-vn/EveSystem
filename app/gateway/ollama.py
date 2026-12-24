"""Hỏi model chạy trên máy trong mạng nội bộ qua Ollama. Không ra Internet, không tính tiền.

Cách ghép lượt hỏi, công cụ lấy theo EveBrain (server/eve/providers/ollama.py, MIT).
"""

import ipaddress
import json
import re

from .deepseek import functions
from .hearing import Meter, count
from .net import MODEL, MOST_TOKENS, AiError, call, lines, read_json

# Model lớn cần vài phút để nạp vào bộ nhớ ở câu hỏi đầu tiên.
QUIET = 300
# Khoảng 16.000 token, đủ cho phần trích từ Second Brain. Máy thiếu RAM thì Ollama báo lỗi.
CONTEXT = 16_384
# Tiếng Việt khoảng ba chữ một token, chừa chỗ cho câu trả lời.
MOST_LETTERS = (CONTEXT - MOST_TOKENS) * 3
ADDRESS = re.compile(r"https?://(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})")
INNER = [
    ipaddress.ip_network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
]
BAD_ADDRESS = "Địa chỉ Ollama phải là IP nội bộ kèm cổng, ví dụ http://10.0.0.5:11434"
NOT_THERE = "Không tới được Ollama. Kiểm tra máy đó, tường lửa, dòng EVE_OLLAMA trong file .env"


def check_address(url):
    """Chỉ nhận IP trong mạng nội bộ, để cổng AI không bị lợi dụng gọi đi nơi khác."""
    found = ADDRESS.fullmatch(url) if isinstance(url, str) else None
    try:
        good = found and int(found[2]) < 65536
        good = good and any(ipaddress.ip_address(found[1]) in net for net in INNER)
    except ValueError:
        good = False
    if not good:
        raise AiError("refused", BAD_ADDRESS)
    return url


def _call(url, path, body=None, timeout=15):
    try:
        answer = call(check_address(url) + path, None, body, timeout=timeout)
    except AiError as problem:
        if problem.kind == "down":
            raise AiError("down", NOT_THERE) from None
        raise
    if answer.status == 404:
        raise AiError("model", "Máy chạy Ollama chưa có model đang chọn")
    if answer.status == 400:
        raise AiError(
            "refused", "Ollama không nhận yêu cầu, model có thể không hỗ trợ công cụ, ảnh"
        )
    if answer.status != 200:
        raise AiError("down", f"Ollama đang lỗi, mã {answer.status}. Có thể máy thiếu bộ nhớ")
    return answer


def models(url):
    rows = read_json(_call(url, "/api/tags")).get("models")
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    names = [row["name"] for row in rows if isinstance(row.get("name"), str)]
    return sorted(name for name in set(names) if MODEL.fullmatch(name))


def _arguments(text):
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        value = None
    return value if isinstance(value, dict) else {}


def body_of(question):
    messages, names = [{"role": "system", "content": question["rules"]}], {}
    for turn in question["turns"]:
        if turn["role"] == "call":
            names[turn["id"]] = turn["name"]
            function = {"name": turn["name"], "arguments": _arguments(turn["arguments"])}
            messages.append(
                {"role": "assistant", "content": "", "tool_calls": [{"function": function}]}
            )
        elif turn["role"] == "result":
            name = names.get(turn["id"], "")
            messages.append({"role": "tool", "tool_name": name, "content": turn["text"]})
        else:
            message = {"role": turn["role"], "content": turn["text"]}
            if "image" in turn:
                message["images"] = [turn["image"].partition(",")[2]]
            messages.append(message)
    body = {
        "model": question["model"],
        "messages": messages,
        "stream": True,
        # Máy trong nhà thường không có card đồ hoạ mạnh, suy nghĩ dài thì phải chờ nhiều phút.
        "think": False,
        "options": {"num_ctx": CONTEXT, "num_predict": MOST_TOKENS},
    }
    if question["tools"]:
        body["tools"] = functions(question["tools"])
    return body


def ask(url, question):
    words = [turn.get("text") or turn["arguments"] for turn in question["turns"]]
    size = len(question["rules"]) + len(json.dumps(question["tools"], ensure_ascii=False))
    if size + sum(map(len, words)) > MOST_LETTERS:
        # Ollama tự cắt phần đầu mà không báo, câu trả lời sẽ thiếu mà anh không biết.
        raise AiError("refused", "Nội dung dài quá sức model trong máy. Bớt nội dung rồi hỏi lại")
    answer = _call(url, "/api/chat", body_of(question), timeout=QUIET)
    meter, usage = Meter(), None
    with answer:
        for row in lines(answer):
            if row.get("error"):
                raise AiError("down", "Ollama báo lỗi khi đang trả lời. Có thể máy thiếu bộ nhớ")
            message = row.get("message") if isinstance(row.get("message"), dict) else {}
            yield from meter.text(str(message.get("content") or ""))
            for item in message.get("tool_calls") or []:
                function = item.get("function") if isinstance(item, dict) else None
                function = function if isinstance(function, dict) else {}
                arguments = json.dumps(function.get("arguments") or {}, ensure_ascii=False)
                # Ollama không đặt mã cho từng lần xin công cụ.
                yield meter.call(f"ollama-{meter.calls + 1}", function.get("name"), arguments)
            if row.get("done"):
                usage = {
                    "in": count(row.get("prompt_eval_count")),
                    "out": count(row.get("eval_count")),
                    "used": None,
                }
                break
    yield meter.finish(usage)
