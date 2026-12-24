"""Safe Mode của MikroTik trong phiên SSH: mất kết nối mà chưa giữ thì thiết bị tự về như cũ.

Chỉ đọc chữ thiết bị in ra để biết đang bật hay tắt, rồi gõ Ctrl X thay người dùng.
"""

import re

CTRL_X = b"\x18"
ESCAPE = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]|\x1b[=>DZ]|\r")
NAME = rb"\[[^\[\]\n]{1,130}\] "
# Dấu nhắc có thể kèm mục đang đứng: [admin@RT] /ip/firewall/filter<SAFE>
SAFE = re.compile(NAME + rb"[^\n<>]{0,80}<SAFE> ?$")
FREE = re.compile(NAME + rb"[^\n<>]{0,80}> ?$")
TAKEN = re.compile(rb"Safe Mode is taken[^\n]*\n[^\n]*\[u/r[^\]\n]*\]\? ?$", re.IGNORECASE)

OFF, WAIT, ON, BUSY = "tat", "cho", "bat", "ban"


class SafeMode:
    """feed() nhận chữ thiết bị in ra, trả về phím cần gõ. state: tình trạng hiện cho người dùng."""

    def __init__(self):
        self.state, self.tail = WAIT, b""
        # Việc làm khi thấy dấu nhắc thường: bật lần đầu, bật lại sau khi giữ, hoặc thôi.
        self.next = "bat"
        # Số lần đã giữ xong, còn thay đổi nào chưa giữ hay không.
        self.kept, self.is_dirty = 0, False

    def feed(self, data):
        self.tail = ESCAPE.sub(b"", self.tail + data)[-600:]
        if TAKEN.search(self.tail):
            # Phiên khác đang giữ: không giành, không làm mất thay đổi của người ta.
            self.tail, self.state, self.next = b"", BUSY, ""
            return b"d"
        if SAFE.search(self.tail):
            self.tail = b""
            # Đang chờ thả ra thì đây là dấu nhắc của lệnh gõ trước lúc bấm giữ.
            if self.next not in ("giu", "thoi"):
                self.state, self.next = ON, ""
        elif FREE.search(self.tail):
            self.tail = b""
            return self._free()
        return b""

    def _free(self):
        if self.state == WAIT and self.next:
            job, self.next = self.next, ""
            if job == "bat":
                return CTRL_X
            self.kept, self.is_dirty = self.kept + 1, False
            if job == "giu":
                return CTRL_X
            self.state = OFF
        elif self.state == ON:
            # Người dùng tự bấm Ctrl X, hoặc phiên khác đã giành Safe Mode.
            self.state, self.is_dirty = OFF, False
        return b""

    def typed(self, data):
        if self.state == ON and b"\r" in data:
            self.is_dirty = True

    def keep(self, is_last=False):
        """Giữ mọi thay đổi. is_last: sắp ngắt nên không bật lại."""
        if self.state != ON:
            return b""
        self.state, self.next = WAIT, "thoi" if is_last else "giu"
        return CTRL_X

    def turn_on(self):
        if self.state not in (OFF, BUSY):
            return b""
        self.state, self.next = WAIT, ""
        return CTRL_X
