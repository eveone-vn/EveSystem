"""Trang quản trị của thiết bị: xem chứng chỉ, nhờ trinh-duyet mở trình duyệt, chuyển dữ liệu.

Container trinh-duyet không tự gọi đi đâu được. Trình duyệt trong đó cần kết nối nào thì báo về,
nơi này đồng ý mới gọi tới thiết bị rồi nối hai đầu. Gói tin ghi ở docker/trinh-duyet/browser.py.
"""

import asyncio
import base64
import contextlib
import hashlib
import ipaddress
import json
import logging
import os
import socket
import ssl
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import fence

log = logging.getLogger("eve.cong")

BROWSER = os.environ.get("BROWSER_HOST", "trinh-duyet"), 8092
CONNECT = 10
# Phiên trước vừa đóng thì container trinh-duyet mất vài giây chạy lại từ đầu.
READY = 30
# Phiên vừa bấm đóng thì vài giây sau mới dọn xong.
CLOSING = 5
CHUNK = 64 * 1024
# Đồ của chính EveSystem, không phải thiết bị.
OURS = ("postgres", "openbao", "caddy", BROWSER[0])

OLD_TLS = ("UNSUPPORTED_PROTOCOL", "TLSV1_ALERT_PROTOCOL_VERSION")


class WebProblem(Exception):
    """Nội dung hiện thẳng cho người dùng."""


NO_BROWSER = "Container trinh-duyet chưa chạy, xem trạng thái bằng docker compose ps"
BUSY = "Đang có người mở trang quản trị khác trong EveSystem. Đóng phiên đó trước rồi mở lại"
BROKEN = "Không mở được trình duyệt, xem nhật ký container trinh-duyet"


def is_ours(address):
    """Địa chỉ của chính EveSystem: không để phiên này thành đường vào kho mật khẩu, dữ liệu."""
    ip = ipaddress.ip_address(address)
    if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast:
        return True
    try:
        nets = list(fence.networks(Path("/proc/net/route").read_text()))
    except OSError:
        return False
    for name in OURS:
        with contextlib.suppress(OSError):
            home = ipaddress.ip_address(socket.gethostbyname(name))
            if any(home in net and ip in net for net in nets):
                return True
    return False


def _tls():
    # Chỉ để đọc chứng chỉ, không gửi gì. Thiết bị cũ dùng khoá ngắn cũng phải đọc được.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.set_ciphers("ALL:@SECLEVEL=0")
    return context


class Certificate:
    def __init__(self, raw):
        self.fingerprint = hashlib.sha256(raw).hexdigest().upper()
        key = x509.load_der_x509_certificate(raw).public_key()
        body = key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        # Chromium chỉ bỏ qua cảnh báo cho đúng khoá này.
        self.spki = base64.b64encode(hashlib.sha256(body).digest()).decode()


async def dial(address, port, context=None):
    """Nối tới trang quản trị. context: bắt tay TLS luôn."""
    try:
        async with asyncio.timeout(CONNECT):
            return await asyncio.open_connection(address, port, ssl=context)
    except TimeoutError:
        raise WebProblem(f"Thiết bị không trả lời ở cổng {port} sau {CONNECT} giây") from None
    except ConnectionRefusedError:
        raise WebProblem(
            f"Thiết bị từ chối cổng {port}. Kiểm tra trang quản trị đã bật chưa, đúng cổng chưa"
        ) from None
    except (ssl.SSLError, ConnectionResetError, EOFError) as problem:
        if getattr(problem, "reason", None) in OLD_TLS:
            raise WebProblem(
                "Trang quản trị chỉ có TLS 1.0, 1.1, trình duyệt đời mới không mở. "
                "Nâng firmware hoặc dùng SSH"
            ) from None
        raise WebProblem(
            f"Cổng {port} không dùng HTTPS, hoặc thiết bị chưa có chứng chỉ. "
            "Kiểm tra lại cổng, hoặc chọn HTTP"
        ) from None
    except OSError:
        raise WebProblem("Không có đường mạng tới thiết bị") from None


async def certificate(address, port):
    _, writer = await dial(address, port, _tls())
    tls = writer.get_extra_info("ssl_object")
    raw = tls.getpeercert(binary_form=True)
    writer.close()
    try:
        return Certificate(raw)
    except ValueError:
        raise WebProblem("Không đọc được chứng chỉ của trang quản trị") from None


async def _call(**line):
    reader, writer = await asyncio.open_connection(*BROWSER)
    writer.write(json.dumps(line).encode() + b"\n")
    await writer.drain()
    return reader, writer


def _plain(host):
    """Một IPv6 có nhiều cách viết. Tên miền thì giữ nguyên, không bao giờ trùng với IP."""
    try:
        return str(ipaddress.ip_address(host.strip("[]")))
    except ValueError:
        return host


class Browser:
    """Một trình duyệt trong container trinh-duyet, chỉ tới được đúng một nơi."""

    def __init__(self, address, port):
        self.place = address, port
        self.reader = self.writer = self.id = None
        self.tunnels = set()

    async def open(self, url, spki, size, can_copy=True):
        until = time.monotonic() + READY
        while True:
            answer = await self._ask(url, spki, *size, can_copy)
            if "id" in answer:
                self.id = answer["id"]
                return
            if answer.get("error") == "broken":
                raise WebProblem(BROKEN)
            if answer and time.monotonic() > until - READY + CLOSING:
                raise WebProblem(BUSY)
            if time.monotonic() > until:
                raise WebProblem(NO_BROWSER)
            await asyncio.sleep(0.3)

    async def _ask(self, url, spki, width, height, can_copy):
        """Rỗng là container đang chạy lại, thử lần nữa."""
        self.close()
        try:
            async with asyncio.timeout(READY):
                self.reader, self.writer = await _call(
                    do="open", url=url, spki=spki, width=width, height=height, copy=can_copy
                )
                return json.loads(await self.reader.readline())
        except (TimeoutError, OSError, ValueError):
            return {}

    async def screen(self):
        return await _call(do="screen", id=self.id)

    async def serve(self):
        """Mở đường cho trình duyệt tới khi nó đóng."""
        async with asyncio.TaskGroup() as group:
            while line := await self.reader.readline():
                message = json.loads(line)
                if "want" in message:
                    group.create_task(self._tunnel(message))
                elif message.get("over"):
                    break
            for task in self.tunnels:
                task.cancel()

    async def _tunnel(self, message):
        number, wanted = message["want"], (_plain(message["host"]), message["port"])
        self.tunnels.add(task := asyncio.current_task())
        ends = []
        try:
            if wanted != (_plain(self.place[0]), self.place[1]):
                log.info("Trình duyệt riêng muốn tới %s cổng %s, đã chặn", *wanted)
                raise WebProblem
            ends.append(await dial(*self.place))
            ends.append(await _call(do="tunnel", id=self.id, number=number))
            await join(*ends)
        except WebProblem:
            with contextlib.suppress(OSError):
                self.writer.write(json.dumps({"refuse": number}).encode() + b"\n")
        except OSError:
            pass
        finally:
            self.tunnels.discard(task)
            for _, writer in ends:
                writer.close()

    def close(self):
        if self.writer:
            self.writer.close()


async def join(one, other):
    """Chuyển dữ liệu hai chiều tới khi hai bên đóng hẳn."""

    async def way(reader, writer):
        with contextlib.suppress(OSError):
            while data := await reader.read(CHUNK):
                writer.write(data)
                await writer.drain()
            if writer.can_write_eof():
                writer.write_eof()

    await asyncio.gather(way(one[0], other[1]), way(other[0], one[1]))


# RFB, giao thức màn hình giữa noVNC với Xvnc, xem RFC 6143.
KEY, POINTER, CUT_TEXT = 4, 5, 6
# Số byte của gói có độ dài cố định, tính cả byte loại gói.
FIXED = {0: 20, 3: 10, KEY: 8, 150: 10, 255: 12}
SET_ENCODINGS, FENCE, SET_SIZE = 2, 248, 251
BIGGEST_CUT = 256 * 1024


class Outgoing:
    """Đọc dữ liệu noVNC gửi lên, để biết có người đang gõ phím, di chuột hay không.

    noVNC tự hỏi hình mới liên tục nên có dữ liệu không có nghĩa là có người ngồi đó.
    """

    def __init__(self):
        self.buffer = bytearray()
        # Phiên bản, cách đăng nhập (None), cho dùng chung màn hình.
        self.greetings = [12, 1, 1]

    def _size(self):
        """Độ dài gói đầu tiên trong bộ đệm, None nếu chưa đủ byte để biết."""
        data = self.buffer
        kind = data[0]
        if kind in FIXED:
            return FIXED[kind]
        if kind == POINTER:
            # Bit cao nhất của mặt nạ nút: có thêm một byte cho các nút phụ.
            return None if len(data) < 2 else 6 + (data[1] >> 7)
        head = {SET_ENCODINGS: 4, CUT_TEXT: 8, FENCE: 9, SET_SIZE: 8}.get(kind)
        if head is None:
            raise ValueError
        if len(data) < head:
            return None
        if kind == SET_ENCODINGS:
            return head + 4 * int.from_bytes(data[2:4])
        if kind == CUT_TEXT:
            # Số âm là kiểu bộ nhớ tạm mở rộng (Unicode).
            size = abs(int.from_bytes(data[4:8], signed=True))
            if size > BIGGEST_CUT:
                raise ValueError
            return head + size
        return head + (data[8] if kind == FENCE else 16 * data[6])

    def feed(self, data):
        """Có phím, chuột trong phần vừa nhận không. ValueError là không phải RFB."""
        self.buffer += data
        is_typing = False
        while self.buffer:
            if self.greetings:
                if len(self.buffer) < self.greetings[0]:
                    break
                del self.buffer[: self.greetings.pop(0)]
                continue
            kind, size = self.buffer[0], self._size()
            if size is None or len(self.buffer) < size:
                break
            is_typing |= kind in (KEY, POINTER, CUT_TEXT, 255)
            del self.buffer[:size]
        return is_typing
