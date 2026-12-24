"""Máy có Face ID, vân tay giả lập: tạo khoá, ký thử thách đúng chuẩn WebAuthn."""

import json
import os
from hashlib import sha256
from struct import pack

import cbor2
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256
from webauthn.helpers import bytes_to_base64url as text

USER_PRESENT, USER_VERIFIED, HAS_KEY = 1, 4, 64


class Authenticator:
    def __init__(self, host="eve.internal"):
        self.id = os.urandom(32)
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.host = host
        self.origin = f"https://{host}"
        self.count = 0
        self.verified = USER_VERIFIED

    def _client(self, kind, options):
        data = {"type": kind, "challenge": options["challenge"], "origin": self.origin}
        return json.dumps(data).encode()

    def _data(self, flags=0):
        self.count += 1
        flags |= USER_PRESENT | self.verified
        return sha256(self.host.encode()).digest() + pack(">BI", flags, self.count)

    def _answer(self, **response):
        parts = {name: text(value) for name, value in response.items()}
        return json.dumps(
            {"id": text(self.id), "rawId": text(self.id), "type": "public-key", "response": parts}
        )

    def create(self, options):
        numbers = self.key.public_key().public_numbers()
        x, y = (n.to_bytes(32, "big") for n in (numbers.x, numbers.y))
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: x, -3: y})
        data = self._data(HAS_KEY) + bytes(16) + pack(">H", len(self.id)) + self.id + cose
        return self._answer(
            clientDataJSON=self._client("webauthn.create", options),
            attestationObject=cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data}),
        )

    def sign(self, options):
        client, data = self._client("webauthn.get", options), self._data()
        signature = self.key.sign(data + sha256(client).digest(), ec.ECDSA(SHA256()))
        return self._answer(clientDataJSON=client, authenticatorData=data, signature=signature)
