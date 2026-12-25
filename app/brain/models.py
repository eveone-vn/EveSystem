import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device, Site

KEEP_DELETED = timedelta(days=30)


class Kind(models.TextChoices):
    SITE = "site", "Địa điểm"
    DEVICE = "device", "Thiết bị"
    TASK = "task", "Việc đã ghi"
    PLAN = "plan", "Kế hoạch"
    PROCEDURE = "procedure", "Quy trình"
    EXPIRY = "expiry", "Ngày hết hạn"
    INCIDENT = "incident", "Sự cố"
    BACKUP = "backup", "Backup"
    PLAYBOOK = "playbook", "Kịch bản lệnh"
    FINDING = "finding", "Phát hiện bảo mật"
    DIAGRAM = "diagram", "Sơ đồ mạng"
    SUBNET = "subnet", "Dải IP"
    CONFIG = "config", "Cấu hình thiết bị"
    PAGE = "page", "Trang của anh"
    DOCUMENT = "document", "Tài liệu tải lên"


class Deletable(models.QuerySet):
    def seen_by(self, user):
        """Trang chung, thêm trang riêng của người này. Gọi từ every."""
        return self.filter(models.Q(owner=None) | models.Q(owner=user.pk))

    def alive(self):
        return self.filter(deleted_at=None)

    def trash(self):
        return self.filter(deleted_at__gt=timezone.now() - KEEP_DELETED)

    def expired(self):
        return self.filter(deleted_at__lte=timezone.now() - KEEP_DELETED)


class Shared(models.Manager):
    """Mặc định chỉ thấy trang chung, để không chỗ nào vô tình đưa trang riêng ra ngoài."""

    def get_queryset(self):
        return super().get_queryset().filter(owner=None)


def _owner():
    return models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="chỉ người này thấy",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        editable=False,
    )


@audited(ignore=("body", "number", "updated_at", "author"))
class Page(models.Model):
    """Trang người dùng tự viết. Mỗi lần sửa thêm một bản vào PageVersion."""

    title = models.CharField("tiêu đề", max_length=150)
    body = models.TextField("nội dung", max_length=50_000)
    number = models.PositiveIntegerField("số bản", default=0, editable=False)
    is_pinned = models.BooleanField("đã ghim", default=False)
    device = models.ForeignKey(
        Device,
        verbose_name="ghi chú cho thiết bị",
        on_delete=models.PROTECT,
        related_name="pages",
        null=True,
        blank=True,
    )
    site = models.ForeignKey(
        Site,
        verbose_name="ghi chú cho địa điểm",
        on_delete=models.PROTECT,
        related_name="pages",
        null=True,
        blank=True,
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người sửa",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        editable=False,
    )
    updated_at = models.DateTimeField("sửa lúc", default=timezone.now, editable=False)
    deleted_at = models.DateTimeField("xoá lúc", null=True, editable=False)
    # Có người thì là trang riêng: ghi chú lưu từ trò chuyện, tới khi người đó chia sẻ.
    owner = _owner()

    objects = Shared.from_queryset(Deletable)()
    every = Deletable.as_manager()

    class Meta:
        verbose_name = "trang Second Brain"
        verbose_name_plural = "trang Second Brain"
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(
                Lower("title"),
                condition=models.Q(deleted_at=None, owner=None),
                name="page_title_unique",
            ),
            models.UniqueConstraint(
                Lower("title"),
                "owner",
                condition=models.Q(deleted_at=None, owner__isnull=False),
                name="page_title_once_each",
            ),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("sb-trang", args=[self.pk])

    @property
    def is_private(self):
        """Nhật ký kiểm toán không ghi tên trang riêng."""
        return self.owner_id is not None

    def save_version(self, user, summary=""):
        """Lưu nội dung đang có thành bản mới. Gọi trong transaction, dòng này đã khoá."""
        self.number += 1
        self.author = user
        self.updated_at = timezone.now()
        self.save()
        return self.versions.create(
            number=self.number, title=self.title, body=self.body, summary=summary, author=user
        )


class PageVersion(models.Model):
    """Một bản của trang. Cơ sở dữ liệu chặn sửa, chỉ mất khi trang bị xoá hẳn."""

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField("số bản")
    # Giữ cả tên để [[tên cũ]] trong trang khác vẫn trỏ đúng sau khi đổi tên.
    title = models.CharField("tiêu đề", max_length=150)
    body = models.TextField("nội dung")
    summary = models.CharField("đã sửa gì", max_length=150, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    created_at = models.DateTimeField("lưu lúc", default=timezone.now)

    class Meta:
        verbose_name = "bản của trang"
        verbose_name_plural = "bản của trang"
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["page", "number"], name="page_version_unique")
        ]

    def __str__(self):
        return f"{self.title}, bản {self.number}"


@audited(ignore=("file", "digest", "parts"))
class Document(models.Model):
    """Tài liệu tải lên. File gốc giữ nguyên, phần chữ đọc ra đã ẩn mật khẩu."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField("tên file", max_length=200)
    file = models.CharField(max_length=100, editable=False)
    size = models.PositiveIntegerField("dung lượng", editable=False)
    digest = models.CharField(max_length=64, editable=False)
    # Danh sách {"label": "Trang 3", "text": "..."}.
    parts = models.JSONField(default=list, editable=False)
    hidden = models.PositiveIntegerField("số chỗ đã ẩn", default=0, editable=False)
    is_cut = models.BooleanField("chỉ đọc phần đầu", default=False, editable=False)
    note = models.TextField("ghi chú", max_length=2000, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người tải lên",
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    added_at = models.DateTimeField("tải lên lúc", default=timezone.now, editable=False)
    deleted_at = models.DateTimeField("xoá lúc", null=True, editable=False)

    objects = Deletable.as_manager()

    class Meta:
        verbose_name = "tài liệu"
        verbose_name_plural = "tài liệu"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["digest"], condition=models.Q(deleted_at=None), name="document_once"
            )
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("sb-tai-lieu", args=[self.pk])


class NotForAi(models.Model):
    """Trang người dùng đánh dấu không gửi cho AI. Trợ lý bỏ qua hẳn, không đọc cả tiêu đề."""

    kind = models.CharField(max_length=20, choices=Kind.choices)
    object_id = models.CharField(max_length=36)

    class Meta:
        verbose_name = "trang không gửi AI"
        verbose_name_plural = "trang không gửi AI"
        constraints = [
            models.UniqueConstraint(fields=["kind", "object_id"], name="not_for_ai_once")
        ]

    def __str__(self):
        return f"{self.get_kind_display()} {self.object_id}"


# Đóng trang bên phải thì trang bên trái cũng đóng theo. Hai trang dùng chung một mã.
FOLLOWS = {Kind.CONFIG: Kind.DEVICE, Kind.DIAGRAM: Kind.SITE}


def closed_to_ai(kind):
    """Các dấu làm trang loại này không được gửi cho AI."""
    return NotForAi.objects.filter(kind__in=[kind, FOLLOWS.get(kind, kind)])


class Entry(models.Model):
    """Chỉ mục tìm kiếm. Dựng lại được từ dữ liệu gốc nên không ghi nhật ký kiểm toán."""

    kind = models.CharField(max_length=20, choices=Kind.choices)
    object_id = models.CharField(max_length=36)
    part = models.PositiveIntegerField(default=0)
    label = models.CharField(max_length=80, blank=True)
    title = models.CharField(max_length=200)
    body = models.TextField()
    title_key = models.TextField()
    key = models.TextField()
    device = models.ForeignKey(Device, on_delete=models.CASCADE, null=True, related_name="+")
    site = models.ForeignKey(Site, on_delete=models.CASCADE, null=True, related_name="+")
    # Thiết bị, địa điểm không ghi ngày sửa nên để trống.
    at = models.DateTimeField(null=True)
    owner = _owner()
    vector = models.GeneratedField(
        expression=SearchVector("title_key", weight="A", config="simple")
        + SearchVector("key", weight="B", config="simple"),
        output_field=SearchVectorField(),
        db_persist=True,
    )

    objects = Shared.from_queryset(Deletable)()
    every = Deletable.as_manager()

    class Meta:
        verbose_name = "mục Second Brain"
        verbose_name_plural = "mục Second Brain"
        constraints = [
            models.UniqueConstraint(fields=["kind", "object_id", "part"], name="entry_part_unique")
        ]
        indexes = [
            GinIndex(fields=["vector"], name="entry_vector"),
            models.Index(fields=["kind", "part", "-at"], name="entry_kind_at"),
        ]

    def __str__(self):
        return self.title
