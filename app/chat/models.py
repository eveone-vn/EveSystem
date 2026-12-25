from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from assistant.models import EFFORTS, WAYS, AiUse
from brain.models import Entry
from masking.mask import Masker

from .seal import SealedBytes, SealedJson, SealedText

KEEP = timedelta(days=365)
# Xoá rồi còn nằm trong thùng rác bấy lâu, chỉ Super Admin lấy lại được.
KEEP_DELETED = timedelta(days=90)
# File chọn mà không gửi thì bỏ.
KEEP_LOOSE = timedelta(days=1)


class Alive(models.Manager):
    """Mặc định không thấy thứ đã xoá. Muốn thấy cả thùng rác thì dùng every."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at=None)


class Folder(models.Model):
    """Thư mục riêng của từng tài khoản để xếp các cuộc trò chuyện."""

    name = SealedText(max_length=60)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "thư mục trò chuyện"
        verbose_name_plural = "thư mục trò chuyện"
        ordering = ["pk"]

    def __str__(self):
        return self.name


class Chat(models.Model):
    """Một cuộc trò chuyện. labels đổi nhãn về tên thật, không bao giờ rời EveSystem."""

    title = SealedText(max_length=100)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    folder = models.ForeignKey(
        Folder, on_delete=models.SET_NULL, null=True, blank=True, related_name="chats"
    )
    is_pinned = models.BooleanField(default=False)
    is_unread = models.BooleanField(default=False, db_default=False)
    archived_at = models.DateTimeField(null=True)
    # Thẻ, model, mức suy nghĩ chọn riêng cho cuộc này. Bỏ trống là theo thứ tự dùng.
    way = models.CharField(max_length=20, choices=WAYS, blank=True, db_default="")
    model = models.CharField(max_length=100, blank=True, db_default="")
    effort = models.CharField(max_length=10, choices=EFFORTS, blank=True, db_default="")
    deleted_at = models.DateTimeField(null=True, db_index=True)
    # Trống khi hết 12 tháng không dùng nên tự vào thùng rác.
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    # Đã đọc thứ do người ngoài viết ra. Từ đó việc nhỏ cũng phải hỏi trước.
    read_outside = models.BooleanField(default=False)
    labels = SealedJson(default=dict)
    # Trang người dùng chọn không gửi trong cuộc này, để không hỏi lại mãi.
    refused = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now, db_index=True)

    objects = Alive()
    every = models.Manager()  # noqa: DJ012 (objects phải đứng đầu để làm manager mặc định)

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
    text = SealedText()
    masked = SealedText()
    # Ảnh JPEG đã bôi kín, vẽ lại. Ảnh gốc không bao giờ tới máy chủ.
    image = SealedBytes(null=True)
    # Để danh sách không phải đọc cả ảnh.
    has_image = models.BooleanField(default=False)
    is_planning = models.BooleanField(default=False)
    state = models.CharField(
        max_length=10, choices=State.choices, default=State.WAITING, db_index=True
    )
    # Còn nguyên nhãn, chỉ đổi về tên thật lúc hiện ra.
    answer = SealedText(blank=True)
    error = models.CharField(max_length=300, blank=True)
    rounds = models.PositiveIntegerField(default=0)
    # Số token của vòng cuối, là phần ngữ cảnh đang dùng.
    context = models.PositiveIntegerField(default=0, db_default=0)
    # Người hỏi đang bật Gợi ý câu tiếp theo.
    wants_hint = models.BooleanField(default=False, db_default=False)
    sent_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True)
    # Người hỏi sửa câu này nên câu này, các câu sau bị thay.
    deleted_at = models.DateTimeField(null=True, db_index=True)

    objects = Alive()
    every = models.Manager()  # noqa: DJ012 (objects phải đứng đầu để làm manager mặc định)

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


class Attachment(models.Model):
    """File gửi kèm câu hỏi. Chỉ giữ phần chữ đọc được, không giữ file gốc."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, on_delete=models.CASCADE, null=True, related_name="files")
    name = SealedText(max_length=200)
    text = SealedText()
    # Đúng chữ đã gửi cho AI.
    masked = SealedText(blank=True)
    letters = models.PositiveIntegerField(default=0)
    is_cut = models.BooleanField(default=False)
    # Người gửi đã xem bản đã che rồi bấm Đính kèm.
    is_seen = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "file gửi kèm"
        verbose_name_plural = "file gửi kèm"
        ordering = ["pk"]

    def __str__(self):
        return self.name


class Hint(AiUse):
    """Câu có thể hỏi tiếp, do model nhẹ đoán sau khi trả lời xong."""

    turn = models.OneToOneField(Turn, on_delete=models.CASCADE, related_name="hint")
    state = models.CharField(
        max_length=10, choices=Turn.State.choices, default=Turn.State.WAITING, db_index=True
    )
    text = SealedText(blank=True)
    error = models.CharField(max_length=300, blank=True)
    done_at = models.DateTimeField(null=True)

    class Meta:
        verbose_name = "gợi ý câu tiếp theo"
        verbose_name_plural = "gợi ý câu tiếp theo"

    def __str__(self):
        return self.text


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
    arguments = SealedText()
    # Lời AI nói ngay trước khi xin công cụ này.
    said = SealedText(blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.NEW)
    # Kết quả gửi lại cho AI, đã che.
    output = SealedText(blank=True)
    # Trang đã đọc: [{"kind", "id", "part", "title"}].
    pages = SealedJson(default=list)
    # Trang khớp nhưng đang đánh dấu Không gửi AI. Chỉ báo cho người dùng, không báo cho AI.
    closed = SealedJson(default=list)
    # Những gì hiện trên thẻ, kèm phần cần để hoàn tác.
    result = SealedJson(default=dict)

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
    """Mỗi ngày: cuộc 12 tháng không dùng thì vào thùng rác, quá 90 ngày thì xoá hẳn.

    Chạy ở bộ chạy nền, nơi không có khoá trò chuyện, nên chỉ đọc mã số chứ không đọc nội dung.
    """
    now = now or timezone.now()
    old = Chat.objects.filter(is_pinned=False, updated_at__lt=now - KEEP)
    old.update(deleted_at=now, deleted_by=None)
    for model in (Chat, Turn):
        model.every.filter(deleted_at__lte=now - KEEP_DELETED).only("pk").delete()
    Attachment.objects.filter(turn=None, created_at__lte=now - KEEP_LOOSE).only("pk").delete()
    # Trang gốc đã xoá thì chữ che thêm của nó cũng không giữ lại.
    alive = Entry.every.filter(
        kind=models.OuterRef("kind"),
        object_id=models.OuterRef("object_id"),
        part=models.OuterRef("part"),
    )
    Seen.objects.filter(~models.Exists(alive)).delete()
