from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from assistant.models import AiUse
from brain.models import Entry
from masking.mask import Masker

KEEP = timedelta(days=365)


class Chat(models.Model):
    """Một cuộc trò chuyện. labels đổi nhãn về tên thật, không bao giờ rời EveSystem."""

    title = models.CharField(max_length=100)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    is_pinned = models.BooleanField(default=False)
    # Đã đọc thứ do người ngoài viết ra. Từ đó việc nhỏ cũng phải hỏi trước.
    read_outside = models.BooleanField(default=False)
    labels = models.JSONField(default=dict)
    # Trang người dùng chọn không gửi trong cuộc này, để không hỏi lại mãi.
    refused = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        verbose_name = "cuộc trò chuyện"
        verbose_name_plural = "cuộc trò chuyện"
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("tro-chuyen-xem", args=[self.pk])

    def reveal(self, text):
        return Masker(labels=self.labels).reveal(text)


class Turn(AiUse):
    """Một câu của người dùng cùng câu trả lời."""

    class State(models.TextChoices):
        WAITING = "waiting", "Đang xếp hàng"
        RUNNING = "running", "Đang trả lời"
        HELD = "held", "Đang chờ anh"
        DONE = "done", "Đã trả lời"
        FAILED = "failed", "Không xong"

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="turns")
    # Đã bỏ mật khẩu, khoá. masked là đúng chữ đã gửi đi.
    text = models.TextField()
    masked = models.TextField()
    # Ảnh JPEG đã bôi kín, vẽ lại. Ảnh gốc không bao giờ tới máy chủ.
    image = models.BinaryField(null=True)
    # Để danh sách không phải đọc cả ảnh.
    has_image = models.BooleanField(default=False)
    is_planning = models.BooleanField(default=False)
    state = models.CharField(
        max_length=10, choices=State.choices, default=State.WAITING, db_index=True
    )
    # Còn nguyên nhãn, chỉ đổi về tên thật lúc hiện ra.
    answer = models.TextField(blank=True)
    error = models.CharField(max_length=300, blank=True)
    rounds = models.PositiveIntegerField(default=0)
    sent_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True)

    class Meta:
        verbose_name = "câu trong trò chuyện"
        verbose_name_plural = "câu trong trò chuyện"
        ordering = ["pk"]

    def __str__(self):
        return self.text[:60]

    @property
    def is_busy(self):
        return self.state in (self.State.WAITING, self.State.RUNNING)

    @property
    def is_open(self):
        return self.is_busy or self.state == self.State.HELD


class Step(models.Model):
    """Một lần AI xin dùng công cụ, hoặc trang người dùng tự mở để hỏi."""

    class State(models.TextChoices):
        NEW = "new", "Chưa làm"
        LOOK = "look", "Chờ xem bản đã che"
        ASK = "ask", "Chờ đồng ý"
        RUN = "run", "Đang chạy trên thiết bị"
        DONE = "done", "Đã làm"
        WRONG = "wrong", "Không làm được"
        REFUSED = "refused", "Bị từ chối"
        DECLINED = "declined", "Người dùng không đồng ý"
        UNDONE = "undone", "Đã hoàn tác"

    # Chưa xong thì câu trả lời phải đợi.
    WAITS = (State.LOOK, State.ASK, State.RUN)

    turn = models.ForeignKey(Turn, on_delete=models.CASCADE, related_name="steps")
    # Các bước AI xin cùng một lúc có cùng số vòng. 0 là trang người dùng tự mở để hỏi.
    round = models.PositiveIntegerField(default=0)
    name = models.CharField(max_length=100)
    arguments = models.TextField()
    # Lời AI nói ngay trước khi xin công cụ này.
    said = models.TextField(blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.NEW)
    # Kết quả gửi lại cho AI, đã che.
    output = models.TextField(blank=True)
    # Trang đã đọc: [{"kind", "id", "part", "title"}].
    pages = models.JSONField(default=list)
    # Trang khớp nhưng đang đánh dấu Không gửi AI. Chỉ báo cho người dùng, không báo cho AI.
    closed = models.JSONField(default=list)
    # Những gì hiện trên thẻ, kèm phần cần để hoàn tác.
    result = models.JSONField(default=dict)

    class Meta:
        verbose_name = "bước của trợ lý"
        verbose_name_plural = "bước của trợ lý"
        ordering = ["pk"]

    def __str__(self):
        return self.name

    @property
    def is_reply(self):
        """Đang giữ chữ do thiết bị trả về, là dữ liệu chứ không phải lời của EveSystem."""
        has_text = self.state in (self.State.DONE, self.State.WRONG) and "kept" not in self.result
        return has_text and "run" in self.result


class Seen(models.Model):
    """Bản đã che mà người dùng đã xem, cho phép gửi. Nội dung đổi thì mã băm lệch, phải xem lại."""

    kind = models.CharField(max_length=20)
    object_id = models.CharField(max_length=36)
    part = models.PositiveIntegerField(default=0)
    digest = models.CharField(max_length=64, blank=True)
    # Chữ người dùng tự chọn che thêm, che luôn ở những lần sau.
    hide = models.JSONField(default=list)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "trang đã xem bản che"
        verbose_name_plural = "trang đã xem bản che"
        constraints = [
            models.UniqueConstraint(fields=["kind", "object_id", "part"], name="seen_once")
        ]

    def __str__(self):
        return f"{self.kind} {self.object_id}"


def drop_old(now=None):
    now = now or timezone.now()
    Chat.objects.filter(is_pinned=False, updated_at__lt=now - KEEP).delete()
    # Trang gốc đã xoá thì chữ che thêm của nó cũng không giữ lại.
    alive = Entry.objects.filter(
        kind=models.OuterRef("kind"),
        object_id=models.OuterRef("object_id"),
        part=models.OuterRef("part"),
    )
    Seen.objects.filter(~models.Exists(alive)).delete()
