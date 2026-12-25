"""Nối RDP tới Windows: xem chứng chỉ trước, tự đăng nhập NLA, trình duyệt chỉ lo phần màn hình.

Trình duyệt (IronRDP) nói chuyện kiểu RDCleanPath: phần bắt tay, TLS, đăng nhập đều do cổng làm.
Vì vậy tên, mật khẩu trên máy chủ không bao giờ xuống trình duyệt. Tài liệu của Microsoft:
MS-RDPBCGR (gói mở đầu), MS-CSSP (CredSSP, còn gọi là NLA).
"""

import asyncio
import hashlib
import hmac
import os
import ssl

import spnego
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

CONNECT = 10
LOGIN = 30
# Các kiểu bảo vệ ở gói mở đầu.
TLS, HYBRID, HYBRID_EX = 1, 2, 8
CREDSSP = 6
BIGGEST_TOKEN = 64 * 1024
TO_SERVER = b"CredSSP Client-To-Server Binding Hash\0"
TO_CLIENT = b"CredSSP Server-To-Client Binding Hash\0"
CLEANPATH = 3390

REFUSED = "Máy chủ không nhận tên đăng nhập hoặc mật khẩu"
STATUS = {
    0xC0000064: REFUSED,
    0xC000006A: REFUSED,
    0xC000006D: REFUSED,
    0xC000006E: "Máy chủ chặn tài khoản này đăng nhập từ xa bằng mật khẩu",
    0xC000006F: "Tài khoản bị giới hạn giờ đăng nhập",
    0xC0000071: "Mật khẩu trên máy chủ đã hết hạn, đổi mật khẩu rồi nhập lại vào EveSystem",
    0xC0000072: "Tài khoản đang bị khoá (Disabled) trên máy chủ",
    0xC000015B: "Tài khoản chưa được phép đăng nhập Remote Desktop",
    0xC0000193: "Tài khoản đã hết hạn",
    0xC0000224: "Máy chủ bắt đổi mật khẩu trước khi đăng nhập",
    0xC0000234: "Tài khoản đang bị khoá vì đăng nhập sai nhiều lần",
    0x8009030C: REFUSED,
    0xC0000418: "Máy chủ đã tắt NTLM, EveSystem chưa hỗ trợ đăng nhập chỉ bằng Kerberos",
}


class RdpProblem(Exception):
    """Nội dung hiện thẳng cho người dùng, không có mật khẩu."""


class LoginRefused(RdpProblem):
    pass


class CertificateChanged(RdpProblem):
    def __init__(self, fingerprint):
        super().__init__("Chứng chỉ RDP đã đổi so với lần xác nhận trước")
        self.fingerprint = fingerprint


# DER: chỉ phần nhỏ mà CredSSP, RDCleanPath dùng.


def der(tag, body):
    size = len(body)
    if size < 0x80:
        return bytes([tag, size]) + body
    digits = size.to_bytes((size.bit_length() + 7) // 8)
    return bytes([tag, 0x80 | len(digits)]) + digits + body


def number(value):
    return der(2, value.to_bytes(value.bit_length() // 8 + 1))


def octets(body):
    return der(4, body)


def sequence(*parts):
    return der(0x30, b"".join(parts))


def marked(index, body):
    return der(0xA0 | index, body)


def _head(data):
    """(nhãn, số byte phần đầu, số byte phần thân), None nếu chưa đủ byte để biết."""
    if len(data) < 2:
        return None
    if data[1] < 0x80:
        return data[0], 2, data[1]
    count = data[1] & 0x7F
    if not 1 <= count <= 4:
        raise ValueError
    if len(data) < 2 + count:
        return None
    return data[0], 2 + count, int.from_bytes(data[2 : 2 + count])


def split(data):
    """Tách một mục DER ở đầu: (nhãn, thân, phần còn lại)."""
    head = _head(data)
    if head is None or len(data) < head[1] + head[2]:
        raise ValueError
    tag, start, size = head
    return tag, data[start : start + size], data[start + size :]


def _open(data, tag):
    found, body, _ = split(data)
    if found != tag:
        raise ValueError
    return body


def fields(data):
    """Một SEQUENCE có các mục đánh số [0], [1]... thành {số: nội dung}."""
    body, found = _open(data, 0x30), {}
    while body:
        tag, value, body = split(body)
        if tag & 0xE0 != 0xA0:
            raise ValueError
        found[tag & 0x1F] = value
    return found


# Gói mở đầu X.224.


def _tpkt(body):
    return b"\x03\x00" + (len(body) + 4).to_bytes(2) + body


def request(protocols):
    ask = b"\x01\x00\x08\x00" + protocols.to_bytes(4, "little")
    body = b"\xe0\x00\x00\x00\x00\x00" + b"Cookie: mstshash=EveSystem\r\n" + ask
    return _tpkt(bytes([len(body)]) + body)


def confirm(protocol, flags):
    """Gói trả lời của máy chủ, cổng gửi cho trình duyệt thay máy chủ."""
    choice = bytes([2, flags, 8, 0]) + protocol.to_bytes(4, "little")
    body = b"\xd0\x00\x00\x12\x34\x00" + choice
    return _tpkt(bytes([len(body)]) + body)


def chosen(packet):
    """(kiểu bảo vệ, các khả năng) máy chủ chọn. Kiểu 0 là RDP đời cũ hoặc máy chủ từ chối."""
    answer = packet[11:19]
    if len(answer) < 8 or answer[0] != 2:
        return 0, 0
    return int.from_bytes(answer[4:8], "little"), answer[1]


def public_bytes(key):
    """Khoá công khai đúng kiểu CredSSP đem so: chỉ phần khoá, không có vỏ."""
    if isinstance(key, rsa.RSAPublicKey):
        return key.public_bytes(Encoding.DER, PublicFormat.PKCS1)
    return key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


class Link:
    """Đường nối tới một máy chủ."""

    def __init__(self, reader, writer, protocol, flags):
        self.reader, self.writer = reader, writer
        self.protocol, self.flags = protocol, flags
        tls = writer.get_extra_info("ssl_object")
        self.certificate = tls.getpeercert(binary_form=True)

    @property
    def fingerprint(self):
        return hashlib.sha256(self.certificate).hexdigest().upper()

    @property
    def thumbprint(self):
        """Chỉ để người dùng so với ô Thumbprint của Windows, vốn là SHA-1."""
        return hashlib.sha1(self.certificate, usedforsecurity=False).hexdigest().upper()

    @property
    def public_key(self):
        return public_bytes(x509.load_der_x509_certificate(self.certificate).public_key())

    def close(self):
        self.writer.close()


def _tls():
    # Máy chủ dùng chứng chỉ tự ký, tin hay không là do dấu vân tay đã xác nhận.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


async def reach(address, port, known=None):
    """Nối tới máy chủ, chưa gửi tên, mật khẩu. known: dấu vân tay chứng chỉ đã xác nhận."""
    try:
        async with asyncio.timeout(CONNECT):
            reader, writer = await asyncio.open_connection(address, port)
    except TimeoutError:
        raise RdpProblem(f"Máy chủ không trả lời ở cổng {port} sau {CONNECT} giây") from None
    except ConnectionRefusedError:
        raise RdpProblem(
            f"Máy chủ từ chối cổng {port}. Kiểm tra Remote Desktop đã bật chưa"
        ) from None
    except OSError:
        raise RdpProblem("Không có đường mạng tới máy chủ") from None
    try:
        async with asyncio.timeout(CONNECT):
            writer.write(request(TLS | HYBRID | HYBRID_EX))
            head = await reader.readexactly(4)
            if head[0] != 3:
                raise ValueError
            packet = head + await reader.readexactly(int.from_bytes(head[2:]) - 4)
            protocol, flags = chosen(packet)
            if protocol not in (HYBRID, HYBRID_EX):
                raise RdpProblem(
                    "Máy chủ chưa bật Network Level Authentication (NLA). "
                    "Bật ở System Properties, tab Remote rồi thử lại"
                )
            await writer.start_tls(_tls())
        link = Link(reader, writer, protocol, flags)
    except RdpProblem:
        writer.close()
        raise
    except (TimeoutError, OSError, EOFError, ValueError):
        writer.close()
        raise RdpProblem(f"Cổng {port} trả lời nhưng không bắt tay RDP được") from None
    if known and not hmac.compare_digest(link.fingerprint, known):
        link.close()
        raise CertificateChanged(link.fingerprint)
    return link


def account(username):
    """(tên, domain). Dấu .\\ là tài khoản trên chính máy chủ đó."""
    domain, slash, name = username.partition("\\")
    if not slash:
        return username, ""
    return name, "" if domain == "." else domain


def _binding(label, nonce, key):
    return hashlib.sha256(label + nonce + key).digest()


async def _token(reader):
    """Một gói TSRequest."""
    data = await reader.readexactly(2)
    while (head := _head(data)) is None:
        data += await reader.readexactly(1)
    if head[0] != 0x30 or head[2] > BIGGEST_TOKEN:
        raise ValueError
    found = fields(data + await reader.readexactly(head[2]))
    if 4 in found:
        status = int.from_bytes(_open(found[4], 2)) & 0xFFFFFFFF
        text = STATUS.get(status, f"Máy chủ từ chối đăng nhập, mã 0x{status:08X}")
        # Tài khoản bị khoá, hết hạn thì nhập lại mật khẩu cũng vô ích.
        raise (RdpProblem if status in STATUS and text != REFUSED else LoginRefused)(text)
    return found


def _ask(**parts):
    numbers = {"nego": 1, "secret": 2, "key": 3, "nonce": 5}
    marks = [marked(numbers[name], body) for name, body in parts.items()]
    return sequence(marked(0, number(CREDSSP)), *marks)


def _nego(token):
    return sequence(sequence(marked(0, octets(token))))


async def login(link, username, password):
    """CredSSP: hai bên chứng minh biết mật khẩu, giữ đúng chứng chỉ, rồi mới giao mật khẩu."""
    try:
        async with asyncio.timeout(LOGIN):
            await _login(link, username, password)
    except (EOFError, OSError):
        raise LoginRefused(
            "Máy chủ ngắt kết nối lúc đăng nhập. Kiểm tra tên, mật khẩu, nhóm Remote Desktop Users"
        ) from None
    except TimeoutError:
        raise RdpProblem(f"Máy chủ không trả lời lúc đăng nhập sau {LOGIN} giây") from None
    except (ValueError, KeyError, IndexError, spnego.exceptions.SpnegoError):
        raise RdpProblem("Máy chủ trả lời đăng nhập không đúng chuẩn NLA") from None


async def _login(link, username, password):
    reader, writer, key = link.reader, link.writer, link.public_key
    name, domain = account(username)
    ntlm = spnego.client(
        f"{domain}\\{name}" if domain else name,
        password,
        protocol="ntlm",
        context_req=spnego.ContextReq.integrity
        | spnego.ContextReq.confidentiality
        | spnego.ContextReq.sequence_detect,
    )
    writer.write(_ask(nego=_nego(ntlm.step())))
    answer = await _token(reader)
    if int.from_bytes(_open(answer[0], 2)) < 5:
        # Bản vá CVE-2018-0886. Thiếu thì có thể bị nghe lén, chiếm phiên.
        raise RdpProblem("Máy chủ thiếu bản vá CredSSP từ năm 2018, cập nhật Windows trước")
    challenge = _open(_open(_open(_open(answer[1], 0x30), 0x30), 0xA0), 4)
    proof, nonce = ntlm.step(challenge), os.urandom(32)
    sealed = ntlm.wrap(_binding(TO_SERVER, nonce, key)).data
    writer.write(_ask(nego=_nego(proof), key=octets(sealed), nonce=octets(nonce)))
    answer = await _token(reader)
    echo = ntlm.unwrap(_open(answer[3], 4)).data
    if not hmac.compare_digest(echo, _binding(TO_CLIENT, nonce, key)):
        raise RdpProblem("Đã dừng: máy trả lời không giữ đúng chứng chỉ của nó, có thể bị giả mạo")
    secret = sequence(
        *(
            marked(index, octets(text.encode("utf-16-le")))
            for index, text in enumerate((domain, name, password))
        )
    )
    secret = sequence(marked(0, number(1)), marked(1, octets(secret)))
    writer.write(_ask(secret=octets(ntlm.wrap(secret).data)))
    await writer.drain()
    if link.protocol == HYBRID_EX:
        # Trả lời sớm: 0 là được vào, 5 là tài khoản không có quyền Remote Desktop.
        if int.from_bytes(await reader.readexactly(4), "little"):
            raise RdpProblem(STATUS[0xC000015B])


# Phần nói chuyện với trình duyệt.


def cleanpath_token(data):
    """Mã nối màn hình trong gói RDCleanPath đầu tiên của trình duyệt."""
    found = fields(data)
    if int.from_bytes(_open(found[0], 2)) != CLEANPATH or 6 not in found:
        raise ValueError
    return _open(found[3], 0x0C).decode()


def cleanpath_answer(link):
    """Trả lời như thể máy chủ chọn TLS thường: trình duyệt không phải đăng nhập NLA nữa."""
    return sequence(
        marked(0, number(CLEANPATH)),
        marked(6, octets(confirm(TLS, link.flags))),
        marked(7, sequence(octets(link.certificate))),
        marked(9, der(0x0C, b"may-chu")),
    )


class Outgoing:
    """Dữ liệu từ trình duyệt tới máy chủ.

    Sửa đúng một chỗ: gói MCS đầu tiên có ghi lại kiểu bảo vệ, Windows so với kiểu đã chọn.
    Đọc độ dài từng gói để biết lúc nào người dùng gõ phím, bấm chuột.
    """

    # Vị trí serverSelectedProtocol tính từ đầu khối TS_UD_CS_CORE (MS-RDPBCGR 2.2.1.3.2).
    CORE, SELECTED = b"\x01\xc0", 212
    # Kênh bộ nhớ tạm. Đổi sang tên mà Windows không biết thì không bên nào chép, dán được.
    CLIPBOARD, NOTHING = b"cliprdr\0", b"khongco\0"

    def __init__(self, protocol, can_copy=True):
        self.protocol, self.is_first, self.rest = protocol, True, b""
        self.can_copy = can_copy

    def feed(self, data):
        """Trả về (dữ liệu để gửi đi, có thao tác của người dùng không)."""
        self.rest += data
        out, is_typing = b"", False
        while (size := self._size()) and len(self.rest) >= size:
            packet, self.rest = self.rest[:size], self.rest[size:]
            if self.is_first:
                packet, self.is_first = self._mend(packet), False
                if not self.can_copy:
                    packet = packet.replace(self.CLIPBOARD, self.NOTHING)
            # Gói phím, chuột kiểu nhanh: hai bit thấp là 0. Gói thường bắt đầu bằng 3.
            is_typing = is_typing or packet[0] & 3 == 0
            out += packet
        return out, is_typing

    def _size(self):
        rest = self.rest
        if len(rest) < 4:
            return 0
        if rest[0] == 3:
            size = int.from_bytes(rest[2:4])
        elif rest[1] & 0x80:
            size = int.from_bytes(rest[1:3]) & 0x7FFF
        else:
            size = rest[1]
        if size < 2:
            raise ValueError
        return size

    def _mend(self, packet):
        at = packet.find(self.CORE)
        while at >= 0:
            size = int.from_bytes(packet[at + 2 : at + 4], "little")
            spot = at + self.SELECTED
            if self.SELECTED + 4 <= size <= len(packet) - at:
                if packet[spot : spot + 4] == TLS.to_bytes(4, "little"):
                    mended = self.protocol.to_bytes(4, "little")
                    return packet[:spot] + mended + packet[spot + 4 :]
            at = packet.find(self.CORE, at + 1)
        raise ValueError
