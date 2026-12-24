"""Thiết bị giả trả lời SSH, chạy trong tiến trình kiểm thử."""

import socket
import threading
import time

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

    def check_channel_exec_request(self, channel, command):
        """MikroTik, Linux: chạy một lệnh, in kết quả rồi đóng kênh."""
        command = command.decode()
        self.device.commands.append(command)
        text = self.device.answers.get(command)

        def answer():
            time.sleep(0.05)  # để phần nhận lệnh kịp báo thành công trước
            channel.sendall((text if text is not None else "bad command name").encode())
            channel.send_exit_status(0 if text is not None else 1)
            channel.close()

        threading.Thread(target=answer, daemon=True).start()
        return True


class FakeDevice:
    """old: chỉ biết thuật toán SHA-1 như switch đời cũ."""

    def __init__(self, case, old=False):
        self.host_key = paramiko.RSAKey.generate(2048) if old else paramiko.ECDSAKey.generate()
        self.old, self.client_key = old, None
        self.tried, self.sizes, self.typed = [], [], b""
        # Lệnh nào trả lời gì. pages: chia trang kiểu --More--, mỗi trang ngần ấy dòng.
        self.answers, self.commands, self.pages, self.prompt = {}, [], 0, "sw1>"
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
            while (channel := transport.accept(20)) is not None:
                if rules.ready.wait(0.3):
                    channel.sendall(f"Chào anh\r\n{self.prompt}".encode())
                    self._shell(channel)
                    return
        except (paramiko.SSHException, EOFError, OSError):
            return

    def _print(self, channel, text):
        lines = text.split("\n")
        for start in range(0, len(lines), self.pages or len(lines)):
            if start:
                channel.sendall(b"--More-- ")
                while channel.recv(1) != b" ":
                    pass
                channel.sendall(b"\r         \r")
            part = lines[start : start + (self.pages or len(lines))]
            channel.sendall("".join(f"{line}\r\n" for line in part).encode())
        channel.sendall(self.prompt.encode())

    def _shell(self, channel):
        line, silent = b"", False
        while data := channel.recv(1024):
            self.typed += data
            for byte in data:
                char = bytes([byte])
                if char not in b"\r\n":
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
                elif (text := self.answers.get(line.decode())) is not None:
                    channel.sendall(b"\r\n")
                    self._print(channel, text)
                else:
                    self.commands.append(line.decode())
                    channel.sendall(f"\r\n{self.prompt}".encode())
                line = b""
