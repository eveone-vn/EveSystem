"""Máy chủ RDP giả: bắt tay, TLS, NLA thật, sau đó trả lại đúng những gì nhận được."""

import os
import socket
import ssl
import tempfile
import threading
from datetime import timedelta
from unittest import mock

import spnego
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID
from django.utils import timezone

from connect import rdp

USER, PASSWORD = "eve-rdp", "Mật-khẩu 9"


def _certificate():
    key = rsa.generate_private_key(65537, 2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "srv-dc")])
    now = timezone.now()
    made = (
        x509.CertificateBuilder(name, name, key.public_key(), x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    private = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    return made, private + made.public_bytes(Encoding.PEM)


def _unwrap(nego):
    """Mã NTLM nằm trong bốn lớp vỏ của NegoData."""
    for _ in range(4):
        nego = rdp.split(nego)[1]
    return nego


class FakeWindows:
    """protocol: kiểu bảo vệ máy chủ chọn. early: mã trả lời sớm của HYBRID_EX, 0 là cho vào."""

    def __init__(self, case, protocol=rdp.HYBRID_EX, early=0, version=6, status=0xC000006D):
        self.protocol, self.early, self.version = protocol, early, version
        # Khoá sai trong lần chứng minh cuối, giống máy đứng giữa.
        self.status, self.is_fake = status, False
        self.logins, self.refused, self.received = [], 0, b""
        root = tempfile.TemporaryDirectory()
        case.addCleanup(root.cleanup)
        users, pem = os.path.join(root.name, "users"), os.path.join(root.name, "pem")
        self.certificate, data = _certificate()
        with open(users, "w", encoding="utf-8") as file:
            file.write(f"CONGTY:{USER}:{PASSWORD}\n:{USER}:{PASSWORD}\n")
        with open(pem, "wb") as file:
            file.write(data)
        case.enterContext(mock.patch.dict(os.environ, NTLM_USER_FILE=users))
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(pem)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port, self.links = self.server.getsockname()[1], []
        case.addCleanup(self.close)
        threading.Thread(target=self._accept, daemon=True).start()

    @property
    def fingerprint(self):
        return self.certificate.fingerprint(hashes.SHA256()).hex().upper()

    def close(self):
        try:
            self.server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        for link in [self.server, *self.links]:
            link.close()

    def _accept(self):
        while True:
            try:
                link, _ = self.server.accept()
            except OSError:
                return
            self.links.append(link)
            threading.Thread(target=self._serve, args=(link,), daemon=True).start()

    def _serve(self, link):
        try:
            head = link.recv(4)
            link.recv(int.from_bytes(head[2:]) - 4)
            link.sendall(rdp.confirm(self.protocol, 0x1F))
            if self.protocol == rdp.TLS:
                return
            with self.tls.wrap_socket(link, server_side=True) as secure:
                self.links.append(secure)
                if self._login(secure):
                    self._echo(secure)
        except (OSError, ValueError):
            return

    def _echo(self, link):
        while data := link.recv(65536):
            self.received += data
            link.sendall(data)

    def _answer(self, link, **parts):
        numbers = {"nego": 1, "key": 3, "status": 4}
        marks = [rdp.marked(numbers[name], body) for name, body in parts.items()]
        link.sendall(rdp.sequence(rdp.marked(0, rdp.number(self.version)), *marks))

    def _login(self, link):
        ntlm = spnego.server(protocol="ntlm")
        token = _unwrap(rdp.fields(link.recv(65536))[1])
        self._answer(link, nego=rdp._nego(ntlm.step(token)))
        found = rdp.fields(link.recv(65536))
        try:
            ntlm.step(_unwrap(found[1]))
        except spnego.exceptions.SpnegoError:
            self.refused += 1
            self._answer(link, status=rdp.der(2, self.status.to_bytes(4)))
            return False
        nonce, key = rdp.split(found[5])[1], rdp.public_bytes(self.certificate.public_key())
        sent = ntlm.unwrap(rdp.split(found[3])[1]).data
        if sent != rdp._binding(rdp.TO_SERVER, nonce, key):
            return False
        echo = rdp._binding(rdp.TO_CLIENT, nonce, b"khac" if self.is_fake else key)
        self._answer(link, key=rdp.octets(ntlm.wrap(echo).data))
        secret = ntlm.unwrap(rdp.split(rdp.fields(link.recv(65536))[2])[1]).data
        inner = rdp.fields(rdp.split(rdp.fields(secret)[1])[1])
        self.logins.append(
            tuple(rdp.split(inner[index])[1].decode("utf-16-le") for index in range(3))
        )
        if self.protocol == rdp.HYBRID_EX:
            link.sendall(self.early.to_bytes(4, "little"))
        return not self.early
