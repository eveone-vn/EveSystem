import time
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property

from access import scope
from audit.tracking import audited
from gateway import effort
from gateway.addresses import is_inside
from gateway.catalog import BY_ID, CARDS, LOCAL, default_of
from masking.mask import Masker

from . import prices

KEEP = timedelta(days=365)
# Bản đã che mà không gửi thì không giữ lâu.
KEEP_UNSENT = timedelta(days=7)
WARN_AT = Decimal("0.8")


# Mã, tên thẻ lấy ở gateway/catalog.py để hai bên không lệch nhau.
WAYS = [(card.id, card.label) for card in CARDS]
OLD_WAYS = [
    ("chatgpt", "Gói ChatGPT"),
    ("openai", "API key của OpenAI"),
    ("claude", "API key của Claude"),
    ("deepseek", "API key của DeepSeek"),
    ("ollama", "Ollama trong mạng nội bộ"),
]
EFFORTS = list(effort.NAMES.items())


class Job(models.TextChoices):
    QUESTION = "question", "Hỏi đáp"
    EXPLAIN = "explain", "Giải thích lỗi"
    TRANSLATE = "translate", "Dịch, tóm tắt thông báo"
    SUGGEST = "suggest", "Gợi ý kịch bản"
    DRAFT = "draft", "Soạn nháp kịch bản"
    SUMMARIZE = "summarize", "Tóm tắt việc đã làm"
    FINDING = "finding", "Giải thích kết quả kiểm tra"
    LAYOUT = "layout", "Gợi ý bố trí sơ đồ"
    PACE = "pace", "Đề xuất chu kỳ đọc"
    TEST = "test", "Thử AI"
    PICK = "pick", "Chọn model việc nền"
    BRIEF = "brief", "Viết tóm tắt sự cố"
    ASSESS = "assess", "Tóm tắt đánh giá hệ thống"


class State(models.TextChoices):
    REVIEW = "review", "Chờ anh xem bản đã che"
    WAITING = "waiting", "Đang xếp hàng"
    RUNNING = "running", "Đang trả lời"
    DONE = "done", "Đã trả lời"
    FAILED = "failed", "Không xong"
    DROPPED = "dropped", "Không gửi"


BUSY = (State.WAITING, State.RUNNING)


@audited(ignore=("listed", "ollama_listed", "warned_month", "picks"))
class AiSettings(models.Model):
    """Cách dùng AI chung, chỉ có một dòng. API key, mã đăng nhập nằm trong cổng AI, không ở đây."""

    is_on = models.BooleanField("bật AI", default=True)
    monthly_usd = models.DecimalField(
        "trần mỗi tháng (USD)",
        max_digits=6,
        decimal_places=2,
        default=20,
        validators=[MinValueValidator(1), MaxValueValidator(500)],
    )
    # Tháng đã báo mức 80%, dạng "2026-12", để mỗi tháng chỉ báo một lần.
    warned_month = models.CharField(max_length=7, blank=True, editable=False)
    # Model việc nền. Tự động thì lấy hãng của MAIN, model nằm trong picks.
    bg_auto = models.BooleanField("tự chọn model việc nền", default=True, db_default=True)
    bg_way = models.CharField(
        "thẻ chạy việc nền", max_length=20, choices=WAYS, blank=True, default="", db_default=""
    )
    bg_model = models.CharField(
        "model việc nền", max_length=100, blank=True, default="", db_default=""
    )
    bg_effort = models.CharField(
        "mức suy nghĩ việc nền",
        max_length=10,
        choices=EFFORTS,
        blank=True,
        default="off",
        db_default="off",
    )
    # {thẻ: {"light", "mid", "ladder", "sig", "checked", "retry"}}, xem picks.py.
    picks = models.JSONField(
        default=dict, db_default=models.Value({}, models.JSONField()), editable=False
    )

    # Các cột của v0.1.6, không dùng nữa. Giữ lại để quay về bản đó vẫn chạy.
    way = models.CharField(max_length=10, choices=OLD_WAYS, default="chatgpt", editable=False)
    chatgpt_model = models.CharField(max_length=80, blank=True, editable=False)
    openai_model = models.CharField(max_length=80, default="gpt-6.2-sol", editable=False)
    claude_model = models.CharField(max_length=80, default="claude-opus-5-6", editable=False)
    deepseek_model = models.CharField(max_length=80, default="deepseek-flash", editable=False)
    ollama_url = models.CharField(max_length=60, blank=True, editable=False)
    ollama_model = models.CharField(max_length=80, blank=True, editable=False)
    listed = models.JSONField(default=list, editable=False)
    ollama_listed = models.JSONField(default=list, editable=False)

    class Meta:
        verbose_name = "kết nối AI"
        verbose_name_plural = "kết nối AI"

    def __str__(self):
        return "trợ lý AI"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    @staticmethod
    def spent():
        """USD đã dùng trong tháng này, theo giờ Việt Nam. Cách không tính tiền thì ghi 0."""
        start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        # Trần tiền là của cả công ty, nên tính cả câu của người khác mà người này không thấy.
        with scope.everything():
            asked = [
                # Câu đã vào thùng rác vẫn là tiền đã dùng.
                use._base_manager.filter(cost__gt=0, started_at__gte=start).aggregate(
                    total=Sum("cost")
                )
                for use in AiUse.__subclasses__()
            ]
        return sum((row["total"] or Decimal(0) for row in asked), Decimal(0))

    @cached_property
    def main(self):
        """Thẻ đang trả lời trước, None khi chưa kết nối thẻ nào."""
        return next(iter(AiCard.connected()), None)

    def is_near_limit(self, spent):
        return spent >= self.monthly_usd * WARN_AT


@audited(ignore=("position", "listed", "listed_at"))
class AiCard(models.Model):
    """Một hãng đã kết nối. Thẻ trên cùng là MAIN, các thẻ sau là dự phòng."""

    way = models.CharField("thẻ", max_length=20, choices=WAYS, unique=True)
    position = models.PositiveIntegerField("thứ tự", default=0)
    # Bỏ trống là model mặc định của hãng.
    model = models.CharField(max_length=100, blank=True)
    effort = models.CharField("mức suy nghĩ", max_length=10, choices=EFFORTS, blank=True)
    address = models.CharField("địa chỉ", max_length=300, blank=True)
    # Tên model nhập tay, cho cổng tương thích không có trang danh sách.
    names = models.JSONField("tên model", default=list)
    # [[tên, [giá vào, giá ra] hoặc None], ...], đọc từ hãng.
    listed = models.JSONField(default=list)
    listed_at = models.DateTimeField(null=True)
    agreed_at = models.DateTimeField("đã xác nhận cảnh báo lúc", null=True)
    # Quản trị viên nhập khi hãng không báo giá qua API. USD cho một triệu token.
    price_in = models.DecimalField("giá token vào", max_digits=8, decimal_places=4, null=True)
    price_out = models.DecimalField("giá token ra", max_digits=8, decimal_places=4, null=True)

    class Meta:
        verbose_name = "thẻ model AI"
        verbose_name_plural = "thẻ model AI"
        ordering = ["position", "pk"]

    def __str__(self):
        return self.label

    @classmethod
    def connected(cls):
        """Các thẻ có ít nhất một key đang bật, đúng thứ tự dùng."""
        cards = cls.objects.prefetch_related("keys")
        return [card for card in cards if any(key.is_on for key in card.keys.all())]

    @property
    def kind(self):
        return BY_ID[self.way]

    @property
    def label(self):
        return self.kind.label

    @property
    def model_names(self):
        return list(self.names) or [row[0] for row in self.listed] or list(self.kind.models)

    @property
    def default_model(self):
        return default_of(self.kind, self.model_names)

    @property
    def used_model(self):
        """Rỗng khi chưa có danh sách của gói ChatGPT, của Ollama."""
        return self.model or self.default_model

    @property
    def is_paid(self):
        """Tính tiền theo lượng dùng."""
        return prices.of(self, self.used_model)[2] != prices.FREE

    @property
    def is_local(self):
        """Nội dung không ra khỏi mạng nội bộ."""
        return self.kind.kind == LOCAL or bool(self.address) and is_inside(self.address)


@audited(ignore=("position", "rests", "reminded_on"))
class AiKey(models.Model):
    """Một key, một tài khoản của thẻ. Giá trị nằm trong cổng AI, ở chỗ tên slot."""

    card = models.ForeignKey(AiCard, on_delete=models.CASCADE, related_name="keys")
    slot = models.CharField(max_length=8, default="main")
    label = models.CharField("tên", max_length=40, blank=True)
    is_on = models.BooleanField("đang bật", default=True)
    position = models.PositiveIntegerField(default=0)
    # {model: [nghỉ tới lúc nào dạng giây, vì sao]}
    rests = models.JSONField(default=dict)
    # Mã của claude setup-token dùng được một năm.
    expires_on = models.DateField("hết hạn", null=True)
    reminded_on = models.DateField(null=True)
    added_at = models.DateTimeField("thêm lúc", default=timezone.now)

    class Meta:
        verbose_name = "key AI"
        verbose_name_plural = "key AI"
        ordering = ["position", "pk"]
        constraints = [models.UniqueConstraint(fields=["card", "slot"], name="ai_key_once")]

    def __str__(self):
        return f"{self.card.label}, {self.label or self.slot}"

    def rest_of(self, model):
        """(tới lúc nào, vì sao) nếu key này đang nghỉ với model đó."""
        until, kind = self.rests.get(model, (0, ""))
        return (until, kind) if until > time.time() else (0, "")

    @property
    def longest_rest(self):
        return max((self.rest_of(model) for model in self.rests), default=(0, ""))


class AiUse(models.Model):
    """Phần chung của mọi thứ có gọi AI. Trần tiền cộng tất cả các bảng kế thừa lớp này."""

    way = models.CharField("gửi qua", max_length=20, choices=WAYS, blank=True)
    model = models.CharField(max_length=100, blank=True)
    effort = models.CharField(
        "mức suy nghĩ", max_length=10, choices=EFFORTS, blank=True, default="", db_default=""
    )
    # Vì sao không dùng thẻ đứng trước, hiện ngay dưới câu trả lời.
    detour = models.CharField(max_length=200, blank=True, default="", db_default="")
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    cost = models.DecimalField("USD", max_digits=10, decimal_places=6, default=0)
    started_at = models.DateTimeField("bắt đầu gọi AI", null=True)

    class Meta:
        abstract = True

    @property
    def is_paid(self):
        return self.cost > 0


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
