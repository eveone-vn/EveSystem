"""Một lượt đang được xử lý: ai hỏi, bảng nhãn của cuộc, nơi lấy dữ liệu."""

from access import scope
from assistant import gather
from masking.mask import Masker

from .models import Step
from .reading import Desk
from .tools import Wrong


class Room:
    def __init__(self, turn, desk=None):
        self.turn, self.chat = turn, turn.chat
        self.user = turn.chat.user
        self.desk = desk or Desk(self.user)
        # Chữ thiết bị trả về có thể nhắc tên ở chi nhánh khác, tên đó cũng phải che.
        with scope.everything():
            known = gather.known_names()
        self.masker = Masker(known=known, labels=self.chat.labels)
        # Điều thẻ hỏi đã hiện, để lúc đồng ý so lại với hiện tại.
        self.shown = {}

    def cover(self, text):
        """Mọi chữ gửi cho AI đều qua đây. Một thiết bị giữ một nhãn suốt cuộc."""
        masked = self.masker.mask(gather.unfence(text))
        if masked.blocked:
            raise Wrong("Còn chỗ giống mật khẩu nên không gửi")
        return masked.text

    def reveal(self, text):
        return self.masker.reveal(text)

    @property
    def letters_read(self):
        """Số chữ trang đã đọc cho câu này, có trần để không gửi cả kho đi."""
        done = self.turn.steps.filter(state=Step.State.DONE)
        return sum(len(step.output) for step in done if step.pages or "run" in step.result)

    def save(self):
        """Lưu nhãn mới, dấu đã đọc nguồn ngoài."""
        self.chat.labels = self.masker.labels
        self.chat.save(update_fields=["labels", "read_outside"])
