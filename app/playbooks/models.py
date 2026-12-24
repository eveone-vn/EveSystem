from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited

from . import content as contents
from .rules import Level


@audited(ignore=("summary",))
class Playbook(models.Model):
    """Một kịch bản. Tên, mô tả ở đây chép từ bản mới nhất để lọc, sắp xếp."""

    name = models.CharField("tên kịch bản", max_length=150)
    summary = models.CharField("mô tả", max_length=300, blank=True)
    number = models.PositiveIntegerField("số bản", default=0, editable=False)
    is_active = models.BooleanField("đang dùng", default=True)
    # Mã của kịch bản có sẵn (starter.py). Trống là do người dùng soạn.
    starter = models.CharField("mã có sẵn", max_length=20, blank=True, editable=False)

    class Meta:
        verbose_name = "kịch bản"
        verbose_name_plural = "kịch bản"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(Lower("name"), name="playbook_name_unique"),
            models.UniqueConstraint(
                fields=["starter"], condition=~models.Q(starter=""), name="playbook_starter_unique"
            ),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("kich-ban", args=[self.pk])

    @property
    def latest(self):
        return self.versions.first()

    def save_version(self, content, level, user):
        """Lưu thành bản mới, luôn ở trạng thái chờ duyệt. Gọi khi đã khoá dòng này."""
        self.name, self.summary = content["name"], content["summary"]
        self.number += 1
        self.save()
        return self.versions.create(
            number=self.number,
            content=content,
            digest=contents.digest(content),
            level=level,
            author=user,
        )


class PlaybookVersion(models.Model):
    """Một bản của kịch bản. Cơ sở dữ liệu chặn sửa, xoá, chỉ cho ghi người duyệt một lần."""

    playbook = models.ForeignKey(Playbook, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField("số bản")
    content = models.JSONField("nội dung")
    digest = models.CharField("mã băm", max_length=64)
    level = models.CharField("mức", max_length=10, choices=Level.choices)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    created_at = models.DateTimeField("lưu lúc", default=timezone.now)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    approved_at = models.DateTimeField("duyệt lúc", null=True)

    class Meta:
        verbose_name = "bản kịch bản"
        verbose_name_plural = "bản kịch bản"
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["playbook", "number"], name="playbook_version_unique")
        ]

    def __str__(self):
        return f"{self.playbook}, bản {self.number}"

    @property
    def is_intact(self):
        return contents.digest(self.content) == self.digest

    def refusal(self):
        """Vì sao bản này không được chạy. Chuỗi rỗng là được chạy."""
        if not self.playbook.is_active:
            return "Kịch bản đã ngừng dùng"
        if self.number != self.playbook.number:
            return "Đã có bản mới hơn"
        if not self.approved_at:
            return "Bản này chưa được duyệt"
        if not self.is_intact:
            return "Nội dung không khớp mã băm lúc lưu"
        try:
            # Bộ phân mức có thể đã chặt hơn kể từ ngày duyệt.
            if contents.check(self.content) != self.level:
                return "Mức của kịch bản đã khác lúc duyệt, lưu lại rồi duyệt lại"
        except contents.Problem as problem:
            return f"Không còn đạt quy tắc: {problem.message}"
        return ""
