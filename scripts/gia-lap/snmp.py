"""Thiết bị SNMP giả lập, chỉ dùng khi kiểm thử. Trả lời SNMP v2c theo file dữ liệu.

Chạy: python snmp.py <file.txt> [cổng]
Mỗi dòng của file: OID|kiểu|giá trị. Kiểu: i số nguyên, s chữ, o OID, c counter32, g gauge32,
t thời gian (1/100 giây), q counter64, f số lẻ (Opaque Float của net-snmp). Bản ghi .snmprec của snmpsim cũng đọc được.
"""

import socket
import struct
import sys
import time

TAGS = {"i": 2, "s": 4, "o": 6, "c": 65, "g": 66, "t": 67, "f": 68, "q": 70}
COUNTERS = (65, 70)
GET, GET_NEXT, RESPONSE, GET_BULK = 0xA0, 0xA1, 0xA2, 0xA5
NO_OBJECT, END_OF_VIEW = b"\x80\x00", b"\x82\x00"
STARTED = time.monotonic()


def tlv(tag, body):
    size = len(body)
    if size < 128:
        return bytes([tag, size]) + body
    length = size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(length)]) + length + body


def number(value):
    return value.to_bytes(value.bit_length() // 8 + 1, "big", signed=True)


def pack_oid(oid):
    out = bytearray([oid[0] * 40 + oid[1]])
    for part in oid[2:]:
        chunk = [part & 0x7F]
        while part := part >> 7:
            chunk.insert(0, 0x80 | part & 0x7F)
        out += bytes(chunk)
    return tlv(6, bytes(out))


def unpack_oid(body):
    oid, part = [body[0] // 40, body[0] % 40], 0
    for byte in body[1:]:
        part = part << 7 | byte & 0x7F
        if not byte & 0x80:
            oid.append(part)
            part = 0
    return tuple(oid)


def read(data, at=0):
    """Một khối TLV: thẻ, nội dung, vị trí khối sau."""
    tag, size, at = data[at], data[at + 1], at + 2
    if size & 0x80:
        count = size & 0x7F
        size, at = int.from_bytes(data[at : at + count], "big"), at + count
    return tag, data[at : at + size], at + size


def parse(text):
    return tuple(int(part) for part in text.strip(".").split("."))


def load(path):
    values = {}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 2:
            continue
        oid, kind, value = line.rstrip("\n").split("|", 2)
        is_hex = kind.endswith("x")
        tag = TAGS.get(kind) or int(kind.rstrip("x"))
        values[parse(oid)] = (tag, bytes.fromhex(value) if is_hex else value)
    return values


def encode(tag, value):
    if isinstance(value, bytes):
        return tlv(tag, value)
    if tag == 4:
        return tlv(tag, value.encode())
    if tag == 6:
        return pack_oid(parse(value))
    if tag == 64:
        return tlv(tag, bytes(parse(value)))
    if tag == 68:
        return tlv(tag, b"\x9f\x78\x04" + struct.pack(">f", float(value)))
    count = int(value or 0)
    if tag in COUNTERS and count:
        # Bộ đếm phải tăng thì mới tính ra băng thông: thêm 125.000 byte (1 Mbit) mỗi giây.
        count += int(125_000 * (time.monotonic() - STARTED))
    return tlv(tag, number(count))


COMMUNITIES = {b"public", b"gia-lap"}


def answer(packet, values, order):
    _, message, _ = read(packet)
    _, version, at = read(message)
    _, community, at = read(message, at)
    if community not in COMMUNITIES:
        return None
    kind, pdu, _ = read(message, at)
    _, request, at = read(pdu)
    _, first, at = read(pdu, at)
    _, second, at = read(pdu, at)
    _, bindings, _ = read(pdu, at)
    asked, at = [], 0
    while at < len(bindings):
        _, binding, at = read(bindings, at)
        asked.append(unpack_oid(read(binding)[1]))

    def after(oid):
        return next((known for known in order if known > oid), None)

    found = []
    if kind == GET:
        for oid in asked:
            found.append((oid, encode(*values[oid]) if oid in values else NO_OBJECT))
    else:
        repeat = int.from_bytes(second, "big") if kind == GET_BULK else 1
        single = int.from_bytes(first, "big") if kind == GET_BULK else len(asked)
        for place, oid in enumerate(asked):
            for _ in range(1 if place < single else min(repeat, 25)):
                step = after(oid)
                found.append((step or oid, encode(*values[step]) if step else END_OF_VIEW))
                if not step:
                    break
                oid = step
    body = b"".join(tlv(0x30, pack_oid(oid) + value) for oid, value in found)
    pdu = tlv(2, request) + tlv(2, b"\0") + tlv(2, b"\0") + tlv(0x30, body)
    return tlv(0x30, tlv(2, version) + tlv(4, community) + tlv(RESPONSE, pdu))


def main(path, port=161):
    values = load(path)
    order = sorted(values)
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("0.0.0.0", int(port)))  # noqa: S104 (mạng thử)
    print(f"Giả lập {path}: {len(values)} giá trị", flush=True)
    while True:
        packet, sender = server.recvfrom(65535)
        # Sai community thì im lặng, giống thiết bị thật.
        if reply := answer(packet, values, order):
            server.sendto(reply, sender)


if __name__ == "__main__":
    main(*sys.argv[1:])
