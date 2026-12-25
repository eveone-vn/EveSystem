"""Nhân viên, vai trò, quyền riêng, yêu cầu xin duyệt. Cách tính quyền ở access/rights.py."""

import secrets
from datetime import timedelta
from hashlib import sha256

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Site

from .catalog import CHOICES, LEVELS, PARTS, RISKS


@audited(ignore=("position",))
class Role(models.Model):
    """Vai trò có sẵn thì không xoá được, quyền của nó vẫn sửa được. Super Admin không nằm ở đây."""

    code = models.SlugField("mã", max_length=20, unique=True)
    name = models.CharField("tên vai trò", max_length=50)
    note = models.CharField("mô tả", max_length=200, blank=True)
    levels = models.JSONField("mức từng chức năng", default=dict)
    risks = models.JSONField("việc rủi ro", default=dict)
    position = models.PositiveSmallIntegerField("thứ tự", default=0)

    class Meta:
        verbose_name = "vai trò"
        verbose_name_plural = "vai trò"
        ordering = ["position", "pk"]
        constraints = [models.UniqueConstraint(Lower("name"), name="access_role_name")]

    def __str__(self):
        return self.name

    @property
    def is_built_in(self):
        return not self.code.startswith("rieng-")


@audited(ignore=("told_at", "signed_out_at"))
class Member(models.Model):
    """Phần thêm của tài khoản nhân viên. Tài khoản không có dòng này, không phải Super Admin thì
    chỉ mở được các trang của chính mình.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="member"
    )
    role = models.ForeignKey(
        Role, verbose_name="vai trò", on_delete=models.PROTECT, related_name="members"
    )
    job = models.CharField("công việc", max_length=100, blank=True)
    # Gồm cả thứ chưa gán chi nhánh, chi nhánh thêm về sau.
    is_everywhere = models.BooleanField("mọi chi nhánh", default=False)
    sites = models.ManyToManyField(
        Site, verbose_name="chi nhánh được giao", related_name="members", blank=True
    )
    ends_on = models.DateField("dùng tới hết ngày", null=True, blank=True)
    activated_at = models.DateTimeField("kích hoạt lúc", null=True, blank=True)
    # Đã đọc thông báo: quản trị xem được các cuộc trò chuyện.
    told_at = models.DateTimeField("đọc thông báo lúc", null=True, blank=True)

    # Mọi phiên đăng nhập mở trước lúc này đều hết hiệu lực.
    signed_out_at = models.DateTimeField("kết thúc phiên lúc", null=True, blank=True)

    class Meta:
        verbose_name = "nhân viên"
        verbose_name_plural = "nhân viên"

    def __str__(self):
        return self.user.shown_name

    @property
    def state(self):
        """on, waiting, off. Mẫu dùng để tô màu."""
        if self.activated_at is None:
            return "waiting"
        return "on" if self.user.is_active and not self.is_over else "off"

    @property
    def state_name(self):
        if self.state == "off" and self.user.is_active:
            return "Hết hạn"
        return {"on": "Đang dùng", "waiting": "Chờ kích hoạt", "off": "Đã khoá"}[self.state]

    @property
    def is_over(self):
        return self.ends_on is not None and self.ends_on < timezone.localdate()


class OwnQuerySet(models.QuerySet):
    def live(self, today=None):
        return self.filter(Q(until=None) | Q(until__gte=today or timezone.localdate()))


@audited()
class Own(models.Model):
    """Quyền riêng của một người, đè lên vai trò. Có chi nhánh thì đè lên cả quyền riêng chung."""

    member = models.ForeignKey(
        Member, verbose_name="nhân viên", on_delete=models.CASCADE, related_name="own"
    )
    site = models.ForeignKey(
        Site,
        verbose_name="chi nhánh",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
    )
    # Mã chức năng, hoặc "!" kèm mã việc rủi ro.
    code = models.CharField("quyền", max_length=3)
    level = models.PositiveSmallIntegerField("mức")
    until = models.DateField("tới hết ngày", null=True, blank=True)

    objects = OwnQuerySet.as_manager()

    class Meta:
        verbose_name = "quyền riêng"
        verbose_name_plural = "quyền riêng"
        constraints = [
            models.UniqueConstraint(
                fields=["member", "site", "code"], name="access_own_one", nulls_distinct=False
            )
        ]

    def __str__(self):
        place = f" ở {self.site}" if self.site_id else ""
        until = f", tới hết {self.until:%d/%m/%Y}" if self.until else ""
        return f"của {self.member}{place}: {self.name}, {self.level_name.lower()}{until}"

    @property
    def is_risk(self):
        return self.code.startswith("!")

    @property
    def name(self):
        return RISKS[self.code[1:]][0] if self.is_risk else PARTS[self.code].name

    @property
    def level_name(self):
        return dict(CHOICES if self.is_risk else LEVELS)[self.level]


def digest(token):
    return sha256(token.encode()).hexdigest()


class Invite(models.Model):
    """Thư mời kích hoạt. Link dùng một lần, hạn 24 giờ. Nội dung thư xoá ngay sau khi gửi."""

    LIFE = timedelta(hours=24)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="invites"
    )
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    token_hash = models.CharField(max_length=64, unique=True)
    to = models.EmailField("gửi tới")
    # Có mật khẩu tạm trong thư nên niêm phong bằng khoá của Kênh gửi.
    sealed_text = models.CharField(max_length=4000, blank=True)
    created_at = models.DateTimeField("tạo lúc", default=timezone.now)
    expires_at = models.DateTimeField("hết hạn lúc")
    is_taken = models.BooleanField(default=False)
    sent_at = models.DateTimeField("gửi lúc", null=True)
    error = models.CharField("lỗi", max_length=300, blank=True)
    used_at = models.DateTimeField("dùng lúc", null=True)

    class Meta:
        verbose_name = "thư mời"
        verbose_name_plural = "thư mời"
        ordering = ["-pk"]

    def __str__(self):
        return f"thư mời của {self.user}"

    @staticmethod
    def new_token():
        return secrets.token_urlsafe(32)

    @property
    def is_open(self):
        return self.used_at is None and self.expires_at > timezone.now()


class AskQuerySet(models.QuerySet):
    def waiting(self):
        return self.filter(state=Ask.State.WAITING, asked_at__gt=timezone.now() - Ask.WAIT)

    def usable(self):
        return self.filter(state=Ask.State.YES, used_at=None, expires_at__gt=timezone.now())


class Ask(models.Model):
    """Xin làm một việc rủi ro. Được duyệt thì dùng đúng một lần, đúng việc, đúng thiết bị đó."""

    LIFE = timedelta(minutes=30)
    # Không ai trả lời thì yêu cầu tự hết hạn.
    WAIT = timedelta(hours=24)

    class State(models.TextChoices):
        WAITING = "waiting", "Chờ duyệt"
        YES = "yes", "Đã duyệt"
        NO = "no", "Từ chối"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="asks"
    )
    risk = models.CharField("việc", max_length=2)
    # Địa chỉ của việc, gồm cả mã thiết bị, đủ để biết đúng việc nào.
    path = models.CharField(max_length=300)
    what = models.CharField("nội dung", max_length=300)
    site = models.ForeignKey(Site, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.CharField("lý do", max_length=300)
    asked_at = models.DateTimeField("xin lúc", default=timezone.now)
    state = models.CharField(max_length=7, choices=State, default=State.WAITING)
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    answered_at = models.DateTimeField("trả lời lúc", null=True)
    answer = models.CharField("trả lời", max_length=300, blank=True)
    expires_at = models.DateTimeField("dùng được tới", null=True)
    used_at = models.DateTimeField("dùng lúc", null=True)

    objects = AskQuerySet.as_manager()

    class Meta:
        verbose_name = "yêu cầu duyệt"
        verbose_name_plural = "yêu cầu duyệt"
        ordering = ["-pk"]

    def __str__(self):
        return f"{RISKS[self.risk][0]}: {self.what}"

    def get_risk_name(self):
        return RISKS[self.risk][0]

    @property
    def is_live(self):
        now = timezone.now()
        if self.state == self.State.WAITING:
            return self.asked_at > now - self.WAIT
        return self.state == self.State.YES and self.used_at is None and self.expires_at > now

    @property
    def shown_state(self):
        if self.used_at:
            return "Đã dùng"
        if self.state != self.State.NO and not self.is_live:
            return "Hết hạn"
        return self.get_state_display()
