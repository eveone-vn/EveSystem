"""Phần chung khi nghe câu trả lời của mọi hãng: đếm, chặn quá dài, đổi về một khuôn."""

from .net import AiError

LONGEST_ANSWER = 60_000
MOST_CALLS = 8
EMPTY = "AI không trả lời"


def count(value):
    return value if isinstance(value, int) and 0 <= value < 10**9 else 0


class Meter:
    def __init__(self):
        self.size = self.calls = 0

    def text(self, text):
        self.size += len(text)
        if self.size > LONGEST_ANSWER:
            raise AiError("refused", "Câu trả lời dài bất thường, đã dừng")
        if text:
            yield {"text": text}

    def call(self, key, name, arguments):
        """AI xin dùng một công cụ. Tên, tham số chưa đáng tin, bên nhận phải tự kiểm tra."""
        if not all(isinstance(value, str) for value in (key, name, arguments)):
            raise AiError("refused", "AI xin dùng công cụ sai khuôn")
        self.calls += 1
        self.size += len(arguments)
        if self.calls > MOST_CALLS or self.size > LONGEST_ANSWER:
            raise AiError("refused", "AI xin dùng công cụ quá nhiều, đã dừng")
        return {"call": {"id": key, "name": name, "arguments": arguments}}

    def finish(self, usage):
        if usage is None:
            raise AiError("down", "AI dừng giữa chừng")
        if not self.size and not self.calls:
            raise AiError("refused", EMPTY)
        return {"done": usage}
