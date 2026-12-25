"""Nói chuyện với Zalo, Telegram, Gmail, Healthchecks.io. Chỉ container gui-tin gọi được.

Khoá nằm trong địa chỉ gọi nên không ghi địa chỉ vào nhật ký, không đưa vào câu báo lỗi.
"""

import json
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from django.conf import settings

from . import letter

TIMEOUT = 15
FIND_SECONDS = 10
ZALO_LIMIT = 2000
TELEGRAM_LIMIT = 4000
NO_INTERNET = "Không kết nối được tới {}. Kiểm tra đường Internet của VM"


class SendError(Exception):
    """Nội dung là câu giải thích cho người dùng."""


def _call(name, url, body=None, headers=None, timeout=TIMEOUT):
    """Trả về (mã HTTP, nội dung JSON). Không tới được thì báo SendError."""
    data = json.dumps(body).encode() if body is not None else None
    request = Request(  # noqa: S310 (địa chỉ gốc cố định trong cấu hình)
        url, data=data, headers={"Content-Type": "application/json", **(headers or {})}
    )
    try:
        with urlopen(request, timeout=timeout) as answer:  # noqa: S310
            status, raw = answer.status, answer.read(1_000_000)
    except HTTPError as error:
        status, raw = error.code, error.read(10_000)
    except (OSError, HTTPException, ValueError):
        raise SendError(NO_INTERNET.format(name)) from None
    try:
        answer = json.loads(raw)
    except ValueError:
        answer = {}
    return status, answer if isinstance(answer, dict) else {}


def _bot(name, base, token, method, body, timeout=TIMEOUT):
    """Zalo Bot, Telegram dùng chung kiểu gọi: /bot<khoá>/<lệnh>, trả về ok, result."""
    url = f"{base}/bot{quote(token, safe=':')}/{method}"
    status, answer = _call(name, url, body=body, timeout=timeout)
    if status == 200 and answer.get("ok"):
        return answer.get("result")
    code = answer.get("error_code") if status == 200 else status
    if code == 429:
        raise SendError(
            "Zalo Bot đã hết hạn mức tin của tháng"
            if name == "Zalo Bot"
            else f"{name} đang giới hạn số tin, chờ rồi gửi lại"
        )
    if code == 408 and method == "getUpdates":
        return []
    if code in (401, 403, 404):
        raise SendError(f"{name} không nhận khoá bot, hoặc bot chưa được nhắn cho người này")
    reason = str(answer.get("description") or f"mã lỗi {code}").replace(token, "***")
    raise SendError(f"{name} từ chối tin: {reason}"[:300])


def _short(text, limit):
    return text if len(text) <= limit else text[: limit - 1] + "…"


def send_chat(channel, text):
    token = channel.secret(channel.chat_kind)
    if channel.chat_kind == channel.Chat.ZALO:
        body = {"chat_id": channel.chat_id, "text": _short(text, ZALO_LIMIT)}
        _bot("Zalo Bot", settings.ZALO_URL, token, "sendMessage", body)
    else:
        body = {"chat_id": channel.chat_id, "text": _short(text, TELEGRAM_LIMIT)}
        body["link_preview_options"] = {"is_disabled": True}
        _bot("Telegram", settings.TELEGRAM_URL, token, "sendMessage", body)


def find_chats(channel):
    """Những người, nhóm vừa nhắn cho bot: [{"id", "name"}]."""
    token = channel.secret(channel.chat_kind)
    name, base = "Telegram", settings.TELEGRAM_URL
    if channel.chat_kind == channel.Chat.ZALO:
        name, base = "Zalo Bot", settings.ZALO_URL
    result = _bot(
        name, base, token, "getUpdates", {"timeout": FIND_SECONDS}, timeout=FIND_SECONDS + TIMEOUT
    )
    found = {}
    _collect(result, found)
    return [{"id": key, "name": title} for key, title in found.items()][:10]


def _collect(node, found):
    """Hai hãng lồng dữ liệu khác nhau, chỉ cần tìm chỗ có chat.id."""
    if isinstance(node, list):
        for item in node:
            _collect(item, found)
    elif isinstance(node, dict):
        chat = node.get("chat")
        if isinstance(chat, dict) and chat.get("id"):
            person = node.get("from") if isinstance(node.get("from"), dict) else {}
            title = (
                chat.get("title")
                or person.get("display_name")
                or " ".join(filter(None, (chat.get("first_name"), chat.get("last_name"))))
                or "Không rõ tên"
            )
            found[str(chat["id"])[:100]] = str(title)[:100]
        for item in node.values():
            _collect(item, found)


def send_mail(channel, subject, text, files=(), to=None):
    """files: [(tên, nội dung, loại)]. to: gửi cho người khác, không phải người nhận cảnh báo."""
    mail = EmailMessage()
    mail["Subject"] = " ".join(subject.split())
    mail["From"] = f"EveSystem <{channel.mail_user}>"
    mail["To"] = to or ", ".join(channel.recipients)
    mail["Date"] = formatdate(localtime=True)
    mail["Message-ID"] = make_msgid(domain="evesystem.invalid")
    mail.set_content(text)
    mail.add_alternative(letter.html(subject, text), subtype="html")
    for name, content, kind in files:
        main, sub = kind.split("/")
        mail.add_attachment(content, maintype=main, subtype=sub, filename=name)
    server = urlsplit(settings.MAIL_URL)
    try:
        if server.scheme == "smtps":
            context = ssl.create_default_context()
            box = smtplib.SMTP_SSL(server.hostname, server.port, timeout=TIMEOUT, context=context)
        else:
            box = smtplib.SMTP(server.hostname, server.port, timeout=TIMEOUT)
        with box:
            box.login(channel.mail_user, channel.secret("mail"))
            box.send_message(mail)
    except smtplib.SMTPAuthenticationError:
        raise SendError("Gmail không nhận App Password. Tạo App Password mới rồi thay") from None
    except smtplib.SMTPRecipientsRefused:
        raise SendError("Gmail không nhận địa chỉ người nhận") from None
    except smtplib.SMTPResponseException as error:
        raise SendError(f"Gmail từ chối email, mã lỗi {error.smtp_code}") from None
    except (OSError, smtplib.SMTPException):
        raise SendError(NO_INTERNET.format("Gmail")) from None


def ping(channel):
    path = channel.secret("ping")
    status, _ = _call("Healthchecks.io", f"{settings.PING_URL}/{quote(path)}")
    if status != 200:
        raise SendError("Healthchecks.io không nhận ping URL này. Kiểm tra lại địa chỉ")


def pause(channel):
    """Báo Healthchecks.io ngừng chờ tín hiệu. Tín hiệu kế tiếp tự bật lại."""
    status, _ = _call(
        "Healthchecks.io",
        f"{settings.PING_API_URL}/checks/{quote(channel.secret('ping'))}/pause",
        body={},
        headers={"X-Api-Key": channel.secret("pause")},
    )
    if status != 200:
        raise SendError("Healthchecks.io không nhận API key. Cần loại read-write của đúng project")
