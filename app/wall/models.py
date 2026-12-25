import hashlib
import ipaddress
from datetime import time, timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Site

NUMBERS = (1, 2)
# Trang mở lại trong khoảng này thì không phải đăng nhập, lâu hơn thì phải đăng nhập.
RELOAD = timedelta(seconds=15)
# Mất mạng lâu hơn mức này thì khoá trong bộ nhớ của trang cũng hết hiệu lực.
LOST = timedelta(hours=2)
# Dải IP rộng hơn mức này thì không tính là đã giới hạn, không được tắt MFA.
NARROW = {4: 24, 6: 64}


def digest(secret):
    """Cơ sở dữ liệu chỉ giữ mã băm. Cookie, khoá đều dài 256 bit nên không cần băm chậm."""
    return hashlib.sha256(secret.encode()).hexdigest()


@audited(ignore=("created_by",))
class Viewer(models.Model):
    """Tài khoản chỉ xem, dùng cho máy phát màn hình giám sát.

    Tài khoản EveSystem đi kèm luôn ở trạng thái ngừng dùng (is_active=False). Nhờ vậy trang đăng
    nhập thường, mọi phiên quản trị đều từ chối, kể cả khi quay về phiên bản cũ.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="viewer"
    )
    note = models.CharField("dùng ở đâu", max_length=200, blank=True)
    # Dạng 10.10.0.5 hoặc 10.10.0.0/24.
    networks = models.JSONField("IP được phép", default=list, blank=True)
    needs_code = models.BooleanField("hỏi mã MFA", default=True)
    is_on = models.BooleanField("đang dùng", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )

    class Meta:
        verbose_name = "tài khoản màn hình"
        verbose_name_plural = "tài khoản màn hình"
        ordering = ["user__username"]

    def __str__(self):
        return self.user.get_username()

    def get_absolute_url(self):
        return reverse("man-hinh-tai-khoan", args=[self.pk])

    def allows(self, ip):
        """Không khai IP nào thì máy nào trong mạng nội bộ cũng được."""
        if not self.networks:
            return True
        if not ip:
            return False
        address = ipaddress.ip_address(ip)
        return any(address in ipaddress.ip_network(row, strict=False) for row in self.networks)

    @property
    def is_narrow(self):
        """Đã giới hạn IP đủ hẹp để cho phép tắt MFA."""
        found = [ipaddress.ip_network(row, strict=False) for row in self.networks]
        return bool(found) and all(row.prefixlen >= NARROW[row.version] for row in found)


class WallSession(models.Model):
    """Một lần đăng nhập của máy phát. Chỉ mở được trang màn hình, không phải phiên quản trị."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    # Quản trị viên bấm Mở màn hình thì phiên đứng tên quản trị viên đó.
    by_admin = models.BooleanField(default=False)
    token_hash = models.CharField(max_length=64, unique=True)
    # Đổi mật khẩu thì mã này đổi theo, phiên cũ hết hiệu lực.
    auth_hash = models.CharField(max_length=128)
    ip = models.GenericIPAddressField("từ địa chỉ")
    browser = models.CharField("trình duyệt", max_length=300, blank=True)
    started_at = models.DateTimeField("mở lúc", default=timezone.now)
    seen_at = models.DateTimeField("liên lạc cuối", default=timezone.now, db_index=True)
    ended_at = models.DateTimeField("đóng lúc", null=True, blank=True)
    end_reason = models.CharField("lý do đóng", max_length=200, blank=True)

    class Meta:
        verbose_name = "phiên màn hình"
        verbose_name_plural = "phiên màn hình"
        ordering = ["-seen_at"]

    def __str__(self):
        return f"{self.user} từ {self.ip}"

    @property
    def is_recent(self):
        """Máy chủ vừa nghe từ màn hình này, mở thêm trang thì không phải đăng nhập."""
        return timezone.now() - self.seen_at <= RELOAD


class WallPage(models.Model):
    """Một cửa sổ đang mở. Khoá chỉ nằm trong bộ nhớ của trang, đóng cửa sổ là mất."""

    session = models.ForeignKey(WallSession, on_delete=models.CASCADE, related_name="pages")
    number = models.PositiveSmallIntegerField("màn hình")
    key_hash = models.CharField(max_length=64, unique=True)
    opened_at = models.DateTimeField(default=timezone.now)
    seen_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "cửa sổ màn hình"
        verbose_name_plural = "cửa sổ màn hình"
        ordering = ["number", "-seen_at"]

    def __str__(self):
        return f"Màn hình {self.number}"

    @property
    def is_recent(self):
        return timezone.now() - self.seen_at <= RELOAD


@audited(ignore=("layout",))
class Screen(models.Model):
    """Cách trình bày của Màn hình 1, Màn hình 2."""

    number = models.PositiveSmallIntegerField("số", primary_key=True)
    title = models.CharField("tên trên màn hình", max_length=60, default="Trung tâm điều hành")
    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.SET_NULL, null=True, blank=True
    )
    # [{"id", "x", "y", "w", "h"}], đã qua layout.clean().
    layout = models.JSONField("bố cục", default=list)
    has_sound = models.BooleanField("âm báo khi có cảnh báo Khẩn cấp", default=True)
    sound_from = models.TimeField("kêu từ", default=time(0))
    sound_to = models.TimeField("kêu tới", default=time(0))
    is_dim = models.BooleanField("giảm sáng ban đêm", default=True)
    dim_from = models.TimeField("giảm sáng từ", default=time(22))
    dim_to = models.TimeField("giảm sáng tới", default=time(6))
    has_robot = models.BooleanField("robot trợ giúp", default=True)

    class Meta:
        verbose_name = "màn hình"
        verbose_name_plural = "màn hình"
        ordering = ["number"]

    def __str__(self):
        return f"Màn hình {self.number}"

    def get_absolute_url(self):
        return reverse("man-hinh-xem", args=[self.number])


class Block(models.Model):
    """Bản vẽ sẵn của một khối, dùng chung cho mọi màn hình nên chỉ tính một lần."""

    key = models.CharField(max_length=60, primary_key=True)
    html = models.TextField(blank=True)
    made_at = models.DateTimeField(db_index=True)

    class Meta:
        verbose_name = "khối số liệu"
        verbose_name_plural = "khối số liệu"

    def __str__(self):
        return self.key
