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

KEEP = timedelta(days=365)
# Bản đã che mà không gửi thì không giữ lâu.
KEEP_UNSENT = timedelta(days=7)
WARN_AT = Decimal("0.8")


class Way(models.TextChoices):
    CHATGPT = "chatgpt", "Gói ChatGPT"
    OPENAI = "openai", "API key của OpenAI"
    CLAUDE = "claude", "API key của Claude"
    DEEPSEEK = "deepseek", "API key của DeepSeek"
    OLLAMA = "ollama", "Ollama trong mạng nội bộ"


# Các cách tính tiền theo lượng dùng, chung một trần mỗi tháng.
PAID = (Way.OPENAI, Way.CLAUDE, Way.DEEPSEEK)


class Job(models.TextChoices):
    QUESTION = "question", "Hỏi đáp"
    EXPLAIN = "explain", "Giải thích lỗi"
    TRANSLATE = "translate", "Dịch, tóm tắt thông báo"
    SUGGEST = "suggest", "Gợi ý kịch bản"
    DRAFT = "draft", "Soạn nháp kịch bản"
    SUMMARIZE = "summarize", "Tóm tắt việc đã làm"
    FINDING = "finding", "Giải thích kết quả kiểm tra"
    LAYOUT = "layout", "Gợi ý bố trí sơ đồ"
    TEST = "test", "Thử AI"


class State(models.TextChoices):
    REVIEW = "review", "Chờ anh xem bản đã che"
    WAITING = "waiting", "Đang xếp hàng"
    RUNNING = "running", "Đang trả lời"
    DONE = "done", "Đã trả lời"
    FAILED = "failed", "Không xong"
    DROPPED = "dropped", "Không gửi"


BUSY = (State.WAITING, State.RUNNING)


@audited(ignore=("listed", "ollama_listed", "warned_month"))
class AiSettings(models.Model):
    """Cách dùng AI, chỉ có một dòng. Mã đăng nhập, API key không ở đây, chúng nằm trong cổng AI."""

    is_on = models.BooleanField("bật AI", default=True)
    way = models.CharField("cách kết nối", max_length=10, choices=Way.choices, default=Way.CHATGPT)
    chatgpt_model = models.CharField("model khi dùng gói ChatGPT", max_length=80, blank=True)
    openai_model = models.CharField("model của OpenAI", max_length=80, default="gpt-6.2-sol")
    claude_model = models.CharField("model của Claude", max_length=80, default="claude-opus-5-6")
    deepseek_model = models.CharField("model của DeepSeek", max_length=80, default="deepseek-flash")
    ollama_url = models.CharField("địa chỉ Ollama", max_length=60, blank=True)
    ollama_model = models.CharField("model trong Ollama", max_length=80, blank=True)
    monthly_usd = models.DecimalField(
        "trần mỗi tháng (USD)",
        max_digits=6,
        decimal_places=2,
        default=20,
        validators=[MinValueValidator(1), MaxValueValidator(500)],
    )
    # Danh sách OpenAI cho gói đang đăng nhập, lấy lại khi kết nối.
    listed = models.JSONField(default=list, editable=False)
    # Danh sách model đã tải về máy chạy Ollama.
    ollama_listed = models.JSONField(default=list, editable=False)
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
        """Model sẽ dùng. Rỗng khi chưa có danh sách của gói ChatGPT, của Ollama."""
        if self.way == Way.CHATGPT:
            return self.chatgpt_model or next(iter(self.listed), "")
        if self.way == Way.OLLAMA:
            return self.ollama_model or next(iter(self.ollama_listed), "")
        return getattr(self, f"{self.way}_model")

    @property
    def is_paid(self):
        return self.way in PAID

    @staticmethod
    def spent():
        """USD đã dùng trong tháng này, theo giờ Việt Nam."""
        start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        asked = [
            use.objects.filter(way__in=PAID, started_at__gte=start).aggregate(total=Sum("cost"))
            for use in AiUse.__subclasses__()
        ]
        return sum((row["total"] or Decimal(0) for row in asked), Decimal(0))

    def is_near_limit(self, spent):
        return self.is_paid and spent >= self.monthly_usd * WARN_AT


class AiUse(models.Model):
    """Phần chung của mọi thứ có gọi AI. Trần tiền cộng tất cả các bảng kế thừa lớp này."""

    way = models.CharField("gửi qua", max_length=10, choices=Way.choices, blank=True)
    model = models.CharField(max_length=80, blank=True)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    cost = models.DecimalField("USD", max_digits=10, decimal_places=6, default=0)
    started_at = models.DateTimeField("bắt đầu gọi AI", null=True)

    class Meta:
        abstract = True

    @property
    def is_paid(self):
        return self.way in PAID


class Ask(AiUse):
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

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    created_at = models.DateTimeField("tạo lúc", default=timezone.now, db_index=True)
    sent_at = models.DateTimeField("bấm Gửi lúc", null=True)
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
