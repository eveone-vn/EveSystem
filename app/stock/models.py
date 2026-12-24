import re
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Case, F, Q, Sum, When
from django.db.models.functions import Coalesce, Lower
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from core.find import has, words
from inventory.models import Device

MAX_QUANTITY = 1_000_000
CODE = re.compile(r"bg-(\d{1,9})", re.IGNORECASE)


class ItemQuerySet(models.QuerySet):
    def with_stock(self):
        """Tồn luôn cộng từ phiếu, không lưu thành cột riêng nên không lệch được."""
        signed = Case(
            When(slips__kind=Slip.Kind.IN, then=F("slips__quantity")),
            default=-F("slips__quantity"),
        )
        return self.annotate(stock=Coalesce(Sum(signed), 0))

    def low(self):
        return (
            self.filter(is_active=True, min_level__gt=0)
            .with_stock()
            .filter(stock__lte=F("min_level"))
        )

    def search(self, text):
        found = self
        for word in words(text):
            found = found.filter(has(("name", "place", "note"), word))
        return found


@audited()
class Item(models.Model):
    name = models.CharField("tên vật tư", max_length=100)
    unit = models.CharField("đơn vị", max_length=20)
    min_level = models.PositiveIntegerField(
        "mức báo sắp hết", default=0, validators=[MaxValueValidator(MAX_QUANTITY)]
    )
    place = models.CharField("nơi cất", max_length=100, blank=True)
    note = models.TextField("ghi chú", max_length=2000, blank=True)
    is_active = models.BooleanField("đang dùng", default=True)

    objects = ItemQuerySet.as_manager()

    class Meta:
        verbose_name = "vật tư"
        verbose_name_plural = "vật tư"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="item_name_unique")]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("vat-tu", args=[self.pk])

    @property
    def level(self):
        """Dùng sau with_stock()."""
        if self.stock == 0:
            return "danger", "Hết"
        if self.min_level and self.stock < self.min_level:
            return "danger", "Sắp hết"
        if self.min_level and self.stock == self.min_level:
            return "warning", "Chạm mức"
        return "ok", "Đủ"


class HandoverQuerySet(models.QuerySet):
    def search(self, text):
        found = self
        for word in words(text):
            lines = HandoverLine.objects.filter(has(("name", "asset_code", "serial"), word))
            match = has(("person", "person_title", "reason"), word) | Q(
                pk__in=lines.values("handover")
            )
            if number := CODE.fullmatch(word):
                match |= Q(pk=int(number[1]))
            found = found.filter(match)
        return found


@audited()
class Handover(models.Model):
    """Biên bản bàn giao, thu hồi. Đã ký hoặc đã huỷ thì khoá lại."""

    class Kind(models.TextChoices):
        GIVE = "give", "Bàn giao"
        RETURN = "return", "Thu hồi"

    kind = models.CharField("loại", max_length=10, choices=Kind.choices, default=Kind.GIVE)
    day = models.DateField("ngày", default=timezone.localdate)
    person = models.CharField("người nhận hoặc người trả", max_length=100)
    person_title = models.CharField("bộ phận, chức vụ", max_length=100, blank=True)
    staff = models.CharField("người phụ trách IT", max_length=100)
    reason = models.CharField("lý do", max_length=255, blank=True)
    note = models.TextField("ghi chú", max_length=2000, blank=True)
    signed_at = models.DateTimeField("ký lúc", null=True, blank=True, editable=False)
    cancel_reason = models.CharField("lý do huỷ", max_length=300, blank=True, editable=False)

    objects = HandoverQuerySet.as_manager()

    class Meta:
        verbose_name = "biên bản"
        verbose_name_plural = "biên bản"
        ordering = ["-day", "-id"]
        constraints = [
            models.CheckConstraint(
                name="handover_signed_or_cancelled",
                condition=Q(signed_at__isnull=True) | Q(cancel_reason=""),
            ),
        ]

    def __str__(self):
        return self.code

    def get_absolute_url(self):
        return reverse("bien-ban", args=[self.pk])

    @property
    def code(self):
        return f"BG-{self.pk:04d}" if self.pk else "Biên bản mới"

    @property
    def is_locked(self):
        return bool(self.signed_at or self.cancel_reason)

    @property
    def state(self):
        if self.cancel_reason:
            return "", "Đã huỷ"
        return ("ok", "Đã ký") if self.signed_at else ("warning", "Chờ ký")


@audited()
class Slip(models.Model):
    """Phiếu nhập, phiếu xuất. Chỉ thêm, ghi nhầm thì lập phiếu ngược lại."""

    class Kind(models.TextChoices):
        IN = "in", "Nhập"
        OUT = "out", "Xuất"

    kind = models.CharField("loại phiếu", max_length=3, choices=Kind.choices)
    item = models.ForeignKey(
        Item, verbose_name="vật tư", on_delete=models.PROTECT, related_name="slips"
    )
    quantity = models.PositiveIntegerField(
        "số lượng", validators=[MinValueValidator(1), MaxValueValidator(MAX_QUANTITY)]
    )
    day = models.DateField("ngày", default=timezone.localdate)
    reason = models.CharField("lý do", max_length=255)
    device = models.ForeignKey(
        Device,
        verbose_name="dùng cho thiết bị",
        on_delete=models.PROTECT,
        related_name="slips",
        null=True,
        blank=True,
    )
    handover = models.ForeignKey(
        Handover,
        verbose_name="biên bản",
        on_delete=models.PROTECT,
        related_name="slips",
        null=True,
        blank=True,
        editable=False,
    )
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người lập",
        on_delete=models.PROTECT,
        related_name="+",
    )
    at = models.DateTimeField("lập lúc", auto_now_add=True)

    class Meta:
        verbose_name = "phiếu kho"
        verbose_name_plural = "phiếu kho"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(name="slip_quantity_positive", condition=Q(quantity__gt=0)),
        ]

    def __str__(self):
        return self.code

    @property
    def code(self):
        letter = "N" if self.kind == self.Kind.IN else "X"
        return f"P{letter}-{self.pk:04d}" if self.pk else "Phiếu mới"


@audited()
class HandoverLine(models.Model):
    """Một thiết bị hoặc một loại vật tư trong biên bản.

    Tên, mã, serial chép lại lúc thêm: sau này sửa hồ sơ thiết bị thì biên bản đã ký không đổi.
    """

    handover = models.ForeignKey(
        Handover, verbose_name="biên bản", on_delete=models.CASCADE, related_name="lines"
    )
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị",
        on_delete=models.PROTECT,
        related_name="handover_lines",
        null=True,
        blank=True,
    )
    item = models.ForeignKey(
        Item,
        verbose_name="vật tư",
        on_delete=models.PROTECT,
        related_name="handover_lines",
        null=True,
        blank=True,
    )
    name = models.CharField("tên", max_length=255)
    asset_code = models.CharField("mã tài sản", max_length=30, blank=True)
    serial = models.CharField("serial", max_length=100, blank=True)
    quantity = models.PositiveIntegerField(
        "số lượng", default=1, validators=[MinValueValidator(1), MaxValueValidator(MAX_QUANTITY)]
    )
    unit = models.CharField("đơn vị", max_length=20, default="Cái")
    condition = models.CharField("tình trạng, phụ kiện", max_length=255, blank=True)

    class Meta:
        verbose_name = "dòng biên bản"
        verbose_name_plural = "dòng biên bản"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                name="line_device_or_item",
                condition=Q(device__isnull=False, item__isnull=True, quantity=1)
                | Q(device__isnull=True, item__isnull=False, quantity__gt=0),
            ),
            models.UniqueConstraint(fields=["handover", "device"], name="line_device_once"),
            models.UniqueConstraint(fields=["handover", "item"], name="line_item_once"),
        ]

    def __str__(self):
        return f"{self.name} trong {self.handover}"

    def fill(self):
        """Chép thông tin của thiết bị hoặc vật tư vào biên bản."""
        if device := self.device:
            model = f"{device.vendor} {device.model}".strip()
            self.name = f"{device.name}, {model}" if model else device.name
            self.asset_code, self.serial, self.quantity = device.asset_code, device.serial, 1
        else:
            self.name, self.unit = self.item.name, self.item.unit


@audited(ignore=("file", "width", "height"))
class HandoverPhoto(models.Model):
    """Ảnh lúc giao, ảnh bản đã ký. Giữ cùng biên bản, không tự xoá sau 12 tháng."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    handover = models.ForeignKey(
        Handover, verbose_name="biên bản", on_delete=models.PROTECT, related_name="photos"
    )
    is_signed = models.BooleanField("bản đã ký", default=False)
    file = models.CharField(max_length=100, editable=False)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    added_at = models.DateTimeField("thêm lúc", default=timezone.now, editable=False)

    class Meta:
        verbose_name = "ảnh biên bản"
        verbose_name_plural = "ảnh biên bản"
        ordering = ["added_at"]

    def __str__(self):
        return f"của {self.handover}"
