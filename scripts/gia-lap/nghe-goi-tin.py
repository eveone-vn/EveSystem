"""Nghe mọi gói tin đi ra từ một container, in mỗi địa chỉ đích một lần. Chỉ dùng khi thử."""

import socket

line = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(3))
known = set()
print("san-sang", flush=True)
while True:
    packet, (_, kind, direction, *_) = line.recvfrom(100)
    # Chỉ gói đi ra (4). ARP không tính vì chỉ hỏi trong mạng, địa chỉ hỏi nằm ở byte 24.
    if direction != 4 or kind not in (0x0800, 0x0806):
        continue
    target = packet[16:20] if kind == 0x0800 else packet[24:28]
    name = ("ip " if kind == 0x0800 else "arp ") + socket.inet_ntoa(target)
    if name not in known:
        known.add(name)
        print(name, flush=True)
