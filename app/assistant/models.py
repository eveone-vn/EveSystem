from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from masking.mask import Masker

from . import prices

KEEP = timedelta(days=365)
# Bản đã che mà không gửi thì không giữ lâu.
KEEP_UNSENT = timedelta(days=7)
WARN_AT = Decimal("0.8")


class Way(models.TextChoices):
    CHATGPT = "chatgpt", "Gói ChatGPT"
    OPENAI = "openai", "API key của OpenAI"


class Job(models.TextChoices):
    QUESTION = "question", "Hỏi đáp"
    EXPLAIN = "explain", "Giải thích lỗi"
    TRANSLATE = "translate", "Dịch, tóm tắt thông báo"
    SUGGEST = "suggest", "Gợi ý kịch bản"
    DRAFT = "draft", "Soạn nháp kịch bản"
    SUMMARIZE = "summarize", "Tóm tắt việc đã làm"
    FINDING = "finding", "Giải thích kết quả kiểm tra"
    TEST = "test", "Thử kết nối"


class State(models.TextChoices):
    REVIEW = "review", "Chờ anh xem bản đã che"
    WAITING = "waiting", "Đang xếp hàng"
    RUNNING = "running", "Đang trả lời"
    DONE = "done", "Đã trả lời"
    FAILED = "failed", "Không xong"
    DROPPED = "dropped", "Không gửi"


BUSY = (State.WAITING, State.RUNNING)


@audited(ignore=("listed", "warned_month"))
class AiSettings(models.Model):
    """Cách dùng AI, chỉ có một dòng. Mã đăng nhập, API key không ở đây, chúng nằm trong cổng AI."""

    is_on = models.BooleanField("bật AI", default=True)
    way = models.CharField("cách kết nối", max_length=10, choices=Way.choices, default=Way.CHATGPT)
    chatgpt_model = models.CharField("model khi dùng gói ChatGPT", max_length=80, blank=True)
    openai_model = models.CharField(
        "model khi dùng API key",
        max_length=80,
        choices=[(name, name) for name in prices.PRICES],
        default=prices.DEFAULT_MODEL,
    )
    monthly_usd = models.DecimalField(
        "trần mỗi tháng (USD)",
        max_digits=6,
        decimal_places=2,
        default=20,
        validators=[MinValueValidator(1), MaxValueValidator(500)],
    )
    # Danh sách OpenAI cho gói đang đăng nhập, lấy lại khi kết nối.
    listed = models.JSONField(default=list, editable=False)
    # Tháng đã báo mức 80%, dạng "2026-12", để mỗi tháng chỉ báo một lần.
    warned_month = models.CharField(max_length=7, blank=True, editable=False)

    class Meta:
        verbose_name = "kết nối AI"
        verbose_name_plural = "kết nối AI"

    def __str__(self):
        return "trợ lý AI"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    @property
    def model(self):
        """Model sẽ dùng. Rỗng khi chưa có danh sách của gói ChatGPT."""
        if self.way == Way.OPENAI:
            return self.openai_model
        return self.chatgpt_model or next(iter(self.listed), "")

    @staticmethod
    def spent():
        """USD đã dùng trong tháng này, theo giờ Việt Nam."""
        start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        asked = Ask.objects.filter(way=Way.OPENAI, started_at__gte=start)
        return asked.aggregate(total=Sum("cost"))["total"] or Decimal(0)

    def is_near_limit(self, spent):
        return self.way == Way.OPENAI and spent >= self.monthly_usd * WARN_AT


class Ask(models.Model):
    """Một lần hỏi AI. Chữ gốc lưu ở đây đã bỏ mật khẩu, khoá.

    labels đổi nhãn về tên thật, không bao giờ rời EveSystem.
    """

    job = models.CharField("việc", max_length=20, choices=Job.choices)
    title = models.CharField("tiêu đề", max_length=200)
    # Trang mà nội dung được lấy ra, để quay lại. Dán tay thì để trống.
    origin_kind = models.CharField(max_length=20, blank=True)
    origin_id = models.CharField(max_length=36, blank=True)
    platform = models.CharField("hãng", max_length=20, blank=True)
    # Các trang đã đọc, dạng [{"kind", "id", "title"}].
    sources = models.JSONField(default=list)

    # Chữ thật, chỉ anh thấy.
    question = models.TextField("câu hỏi")
    data = models.TextField("nội dung kèm theo", blank=True)
    # Chữ đã che, đúng từng chữ sẽ gửi.
    masked_question = models.TextField()
    masked_data = models.TextField(blank=True)
    # Lời dặn đi kèm, giữ lại để biết chính xác đã gửi gì.
    rules = models.TextField()
    labels = models.JSONField(default=dict)
    hidden = models.PositiveIntegerField("số chỗ đã che", default=0)
    is_blocked = models.BooleanField("còn chỗ giống bí mật", default=False)

    state = models.CharField(
        "trạng thái", max_length=10, choices=State.choices, default=State.REVIEW, db_index=True
    )
    answer = models.TextField("AI trả lời", blank=True)
    # Phần đã đọc ra từ câu trả lời theo khuôn, đã đổi nhãn về tên thật.
    result = models.JSONField(default=dict)
    error = models.CharField("lỗi", max_length=300, blank=True)
    way = models.CharField("gửi qua", max_length=10, choices=Way.choices, blank=True)
    model = models.CharField(max_length=80, blank=True)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    cost = models.DecimalField("USD", max_digits=10, decimal_places=6, default=0)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    created_at = models.DateTimeField("tạo lúc", default=timezone.now, db_index=True)
    sent_at = models.DateTimeField("bấm Gửi lúc", null=True)
    started_at = models.DateTimeField("bắt đầu gọi AI", null=True)
    done_at = models.DateTimeField("xong lúc", null=True)

    class Meta:
        verbose_name = "câu hỏi AI"
        verbose_name_plural = "câu hỏi AI"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("hoi-ai-xem", args=[self.pk])

    @property
    def is_busy(self):
        return self.state in BUSY

    def reveal(self, text):
        return Masker(labels=self.labels).reveal(text)

    @property
    def shown_answer(self):
        return self.reveal(self.answer)

    @property
    def letters(self):
        return len(self.rules) + len(self.masked_question) + len(self.masked_data)


def drop_old(now=None):
    now = now or timezone.now()
    Ask.objects.filter(created_at__lt=now - KEEP).delete()
    unsent = Ask.objects.filter(state__in=[State.REVIEW, State.DROPPED])
    unsent.filter(created_at__lt=now - KEEP_UNSENT).delete()
