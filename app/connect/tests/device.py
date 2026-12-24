"""Thiết bị giả trả lời SSH, chạy trong tiến trình kiểm thử."""

import socket
import threading

import paramiko

from connect.ssh import OldTransport

USER, PASSWORD, ENABLE = "eve-admin", 'mat"khau-ê ', "mo-khoa"


class _Rules(paramiko.ServerInterface):
    def __init__(self, device):
        self.device, self.ready = device, threading.Event()

    def get_allowed_auths(self, username):
        return "password,publickey"

    def check_auth_password(self, username, password):
        self.device.tried.append(password)
        good = username == USER and password == PASSWORD
        return paramiko.AUTH_SUCCESSFUL if good else paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        good = self.device.client_key and key.asbytes() == self.device.client_key.asbytes()
        return paramiko.AUTH_SUCCESSFUL if good else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, number):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_pty_request(self, channel, term, width, height, *_):
        self.device.sizes.append((width, height))
        return True

    def check_channel_window_change_request(self, channel, width, height, *_):
        self.device.sizes.append((width, height))
        return True

    def check_channel_shell_request(self, channel):
        self.ready.set()
        return True


class FakeDevice:
    """old: chỉ biết thuật toán SHA-1 như switch đời cũ."""

    def __init__(self, case, old=False):
        self.host_key = paramiko.RSAKey.generate(2048) if old else paramiko.ECDSAKey.generate()
        self.old, self.client_key = old, None
        self.tried, self.sizes, self.typed = [], [], b""
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.links = []
        case.addCleanup(self.close)
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self):
        # shutdown để luồng đang chờ accept() thoát ra, nếu không cổng vẫn mở.
        try:
            self.server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.server.close()
        for link in self.links:
            link.close()

    def _accept(self):
        while True:
            try:
                link, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(link,), daemon=True).start()

    def _serve(self, link):
        transport = (OldTransport if self.old else paramiko.Transport)(link)
        self.links.append(transport)
        if self.old:
            options = transport.get_security_options()
            options.kex = ("diffie-hellman-group14-sha1",)
            options.key_types = ("ssh-rsa",)
        key = self.host_key
        if self.old:
            from connect.ssh import _OldRsa

            key = _OldRsa(key=key.key)
        transport.add_server_key(key)
        rules = _Rules(self)
        try:
            transport.start_server(server=rules)
            channel = transport.accept(20)
        except (paramiko.SSHException, EOFError, OSError):
            return
        if channel is None or not rules.ready.wait(5):
            return
        channel.sendall("Chào anh\r\nsw1>".encode())
        self._shell(channel)

    def _shell(self, channel):
        line, silent = b"", False
        while data := channel.recv(1024):
            self.typed += data
            for byte in data:
                char = bytes([byte])
                if char != b"\r":
                    line += char
                    if not silent:
                        channel.sendall(char)
                    continue
                if silent:
                    good, silent = line == ENABLE.encode(), False
                    channel.sendall(b"\r\nsw1#" if good else b"\r\nAccess denied\r\nsw1>")
                elif line == b"enable":
                    silent = True
                    channel.sendall(b"\r\nPassword: ")
                elif line == b"exit":
                    channel.close()
                    return
                else:
                    channel.sendall(b"\r\nsw1>")
                line = b""
