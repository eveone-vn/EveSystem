"""Máy cố ý yếu để thử bộ quét: Telnet, FTP cho vào không cần mật khẩu, Redis không mật khẩu."""

import socketserver
import threading

INFO = b"# Server\r\nredis_version:7.2.4\r\nos:Linux 6.8 x86_64\r\narch_bits:64\r\nprocess_id:1\r\n"
FTP = {b"USER": b"331 Password please", b"PASS": b"230 Login successful", b"QUIT": b"221 Bye"}


class Telnet(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.sendall(b"\xff\xfd\x18\xff\xfd\x20\xff\xfd\x23\xff\xfd\x27")
        self.request.settimeout(10)
        while self.request.recv(1000):
            self.request.sendall(b"login: ")


class Ftp(socketserver.StreamRequestHandler):
    timeout = 20

    def handle(self):
        self.wfile.write(b"220 (vsFTPd 3.0.5)\r\n")
        for line in self.rfile:
            word = line.split()[0].upper() if line.split() else b""
            self.wfile.write(FTP.get(word, b"502 Not implemented") + b"\r\n")


class Redis(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(10)
        while asked := self.request.recv(1000):
            if b"info" in asked.lower():
                self.request.sendall(b"$%d\r\n%s\r\n" % (len(INFO), INFO))
            else:
                self.request.sendall(b"-ERR unknown command\r\n")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def handle_error(self, *args):
        pass


doors = [Server(("", port), kind) for port, kind in ((23, Telnet), (21, Ftp), (6379, Redis))]
for door in doors[1:]:
    threading.Thread(target=door.serve_forever, daemon=True).start()
doors[0].serve_forever()
