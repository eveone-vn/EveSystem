"""Đánh giá hệ thống theo chuẩn: nhu cầu của từng địa điểm, vòng đời theo model, điểm theo ngày.

Phần này chỉ đọc số liệu đã có, không gửi lệnh nào tới thiết bị.
"""

import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from audit.tracking import audited
from changes.models import Change
from inventory.models import Site
from plans.models import Plan
from work.models import Task


def between(low, high):
    return [MinValueValidator(low), MaxValueValidator(high)]


@audited()
class Need(models.Model):
    """Địa điểm này cần gì. Số chưa biết thì để trống, tiêu chí dùng số đó ghi là Chưa rõ."""

    class Pause(models.TextChoices):
        MINUTES = "phut", "Dưới 15 phút"
        HOURS = "gio", "Khoảng 4 giờ"
        DAY = "ngay", "Một ngày"

    class Rank(models.IntegerChoices):
        ONE = 1, "Cấp độ 1"
        TWO = 2, "Cấp độ 2"
        THREE = 3, "Cấp độ 3"

    site = models.OneToOneField(
        Site, verbose_name="địa điểm", on_delete=models.CASCADE, related_name="need"
    )
    people = models.PositiveIntegerField(
        "số người dùng", null=True, blank=True, validators=between(1, 20_000)
    )
    growth = models.PositiveIntegerField(
        "tăng trưởng trong 3 năm, %", default=20, validators=between(0, 300)
    )
    wired = models.PositiveIntegerField(
        "máy cắm dây", null=True, blank=True, validators=between(0, 20_000)
    )
    cameras = models.PositiveIntegerField("camera", default=0, validators=between(0, 5_000))
    aps = models.PositiveIntegerField("AP Wi-Fi đang có", default=0, validators=between(0, 5_000))
    internet = models.PositiveIntegerField(
        "tổng tốc độ Internet, Mbps", null=True, blank=True, validators=between(1, 100_000)
    )
    ram = models.PositiveIntegerField(
        "RAM máy ảo đang dùng, GB", null=True, blank=True, validators=between(1, 100_000)
    )
    storage = models.DecimalField(
        "dữ liệu máy chủ đang dùng, TB",
        max_digits=7,
        decimal_places=1,
        null=True,
        blank=True,
        validators=between(0, 100_000),
    )
    watts = models.PositiveIntegerField(
        "công suất cần UPS, W", null=True, blank=True, validators=between(1, 1_000_000)
    )
    pause = models.CharField(
        "ngừng mạng chịu được bao lâu", max_length=4, choices=Pause.choices, default=Pause.HOURS
    )
    rank = models.PositiveSmallIntegerField(
        "mục tiêu theo TCVN 14423:2026", choices=Rank.choices, default=Rank.TWO
    )

    class Meta:
        verbose_name = "phiếu nhu cầu"
        verbose_name_plural = "phiếu nhu cầu"

    def __str__(self):
        return f"nhu cầu của {self.site}"

    @property
    def times(self):
        """Hệ số tăng trưởng, 20% thành 1,2."""
        return 1 + self.growth / 100

    @property
    def is_cold(self):
        """Chịu ngừng được một ngày thì để máy dự phòng nguội. Cấp độ 3 đòi dự phòng nóng."""
        return self.pause == self.Pause.DAY and self.rank < self.Rank.THREE


def squeeze(text):
    """Model ghi mỗi nơi một kiểu: WS-C2960X-24TS-L, ws c2960x 24ts-l. So theo chữ, số."""
    return re.sub(r"[^a-z0-9+]", "", text.lower())


@audited()
class LifeEnd(models.Model):
    """Ngày hãng ngừng hỗ trợ một dòng thiết bị. Mỗi dòng phải có link nguồn để kiểm tra lại."""

    vendor = models.CharField("hãng", max_length=60)
    model = models.CharField("model", max_length=60)
    ends_on = models.DateField("hết hỗ trợ ngày")
    source = models.CharField(
        "nguồn", max_length=300, validators=[URLValidator(schemes=["http", "https"])]
    )
    note = models.CharField("ghi chú", max_length=200, blank=True)

    class Meta:
        verbose_name = "vòng đời thiết bị"
        verbose_name_plural = "vòng đời thiết bị"
        ordering = ["vendor", "model"]
        constraints = [
            models.UniqueConstraint(Lower("vendor"), Lower("model"), name="life_end_once")
        ]

    def __str__(self):
        return f"{self.vendor} {self.model}"

    def clean(self):
        # Vài ký tự thì khớp nhầm hàng loạt thiết bị khác.
        if len(squeeze(self.model)) < 3:
            raise ValidationError({"model": "Model cần ít nhất 3 chữ hoặc số"})


@audited()
class Rulebook(models.Model):
    """Bộ tiêu chí, chỉ có một dòng. Trống thì dùng mức mặc định trong criteria.py."""

    # {mã nhóm: tỉ trọng}, {tên hệ số: giá trị}, [mã tiêu chí đã tắt]
    weights = models.JSONField("tỉ trọng", default=dict, blank=True)
    factors = models.JSONField("hệ số", default=dict, blank=True)
    off = models.JSONField("tiêu chí đã tắt", default=list, blank=True)

    class Meta:
        verbose_name = "bộ tiêu chí"
        verbose_name_plural = "bộ tiêu chí"

    def __str__(self):
        return "bộ tiêu chí đánh giá hệ thống"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)


@audited()
class Statement(models.Model):
    """Điều EveSystem không tự biết, quản trị viên khai tay. Có hạn, quá hạn thì lại là Chưa rõ."""

    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.CASCADE, related_name="statements"
    )
    criterion = models.CharField("tiêu chí", max_length=10)
    is_good = models.BooleanField("đạt")
    text = models.CharField("bằng chứng", max_length=300)
    on = models.DateField("ngày kiểm tra", default=timezone.localdate)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người khai",
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "điều khai tay"
        verbose_name_plural = "điều khai tay"
        constraints = [models.UniqueConstraint(fields=["site", "criterion"], name="statement_once")]

    def __str__(self):
        return f"{self.criterion}, {self.site}"


class Score(models.Model):
    """Điểm của một địa điểm trong một ngày. Trong ngày chấm lại thì cập nhật, không thêm dòng."""

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="scores")
    day = models.DateField(default=timezone.localdate)
    at = models.DateTimeField(default=timezone.now)
    points = models.PositiveSmallIntegerField(null=True)
    grade = models.CharField(max_length=20)
    # {mã tiêu chí: trạng thái}
    results = models.JSONField(default=dict)
    # Dấu của sơ đồ lúc chấm, khác đi thì chấm lại.
    mark = models.CharField(max_length=64)

    class Meta:
        verbose_name = "điểm đánh giá"
        verbose_name_plural = "điểm đánh giá"
        ordering = ["site", "-day"]
        constraints = [models.UniqueConstraint(fields=["site", "day"], name="score_once_a_day")]

    def __str__(self):
        return f"{self.site}, {self.day:%d/%m/%Y}"


class Choice(models.Model):
    """Phương án đang chọn của một địa điểm."""

    class Tier(models.IntegerChoices):
        SAVING = 1, "Tiết kiệm"
        BALANCED = 2, "Cân bằng"
        FULL = 3, "Đầy đủ"

    site = models.OneToOneField(Site, on_delete=models.CASCADE, related_name="assess_choice")
    tier = models.PositiveSmallIntegerField(choices=Tier.choices, default=Tier.BALANCED)
    # Mã hạng mục đã bỏ bớt, đã thêm so với phương án. {mã hạng mục: đơn giá, đồng}
    dropped = models.JSONField(default=list)
    added = models.JSONField(default=list)
    prices = models.JSONField(default=dict)

    class Meta:
        verbose_name = "phương án đang chọn"
        verbose_name_plural = "phương án đang chọn"

    def __str__(self):
        return f"{self.get_tier_display()}, {self.site}"


class Made(models.Model):
    """Việc, phiếu, kế hoạch đã tạo từ một hạng mục, để bấm lần nữa không tạo trùng."""

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="+")
    item = models.CharField(max_length=40)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="+", null=True)
    change = models.ForeignKey(Change, on_delete=models.SET_NULL, related_name="+", null=True)
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="+", null=True)

    class Meta:
        verbose_name = "việc tạo từ đánh giá"
        verbose_name_plural = "việc tạo từ đánh giá"
        constraints = [models.UniqueConstraint(fields=["site", "item"], name="made_once")]

    def __str__(self):
        return f"{self.item}, {self.site}"
