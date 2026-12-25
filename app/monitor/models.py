import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from accounts.seal import SealBroken, unseal
from audit.tracking import audited
from inventory.models import Device
from vault.client import SecretLost, VaultProblem, vault

from .profiles import WITH_AGENT, Profile

SNMP_KEY = "eve.snmp-key"


@audited(
    secret=("auth_at", "priv_at", "community_at"),
    ignore=("changed_at", "is_lost", "sealed_auth", "sealed_priv", "sealed_community"),
)
class SnmpAccount(models.Model):
    """Bộ mật khẩu SNMP, dùng chung cho nhiều thiết bị. Mật khẩu nằm trong kho OpenBao."""

    class Version(models.TextChoices):
        V3 = "3", "SNMPv3"
        V2 = "2", "SNMP v2c"

    # Giá trị là tên snmp_exporter hiểu được.
    class Auth(models.TextChoices):
        SHA256 = "SHA256", "SHA-256"
        SHA512 = "SHA512", "SHA-512"
        SHA1 = "SHA", "SHA-1"
        MD5 = "MD5", "MD5, yếu"

    class Priv(models.TextChoices):
        AES128 = "AES", "AES-128"
        AES256 = "AES256", "AES-256"
        AES256C = "AES256C", "AES-256 kiểu Cisco"
        DES = "DES", "DES, yếu"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField("tên bộ mật khẩu", max_length=60)
    version = models.CharField(
        "phiên bản", max_length=1, choices=Version.choices, default=Version.V3
    )
    username = models.CharField("tên người dùng SNMP", max_length=32, blank=True)
    auth_protocol = models.CharField(
        "authentication", max_length=10, choices=Auth.choices, default=Auth.SHA256
    )
    priv_protocol = models.CharField(
        "privacy", max_length=10, choices=Priv.choices, default=Priv.AES128
    )
    # Lúc cất vào kho mật khẩu. Để trống là kho chưa có phần này.
    auth_at = models.DateTimeField("authentication password", null=True, blank=True)
    priv_at = models.DateTimeField("privacy password", null=True, blank=True)
    community_at = models.DateTimeField("community", null=True, blank=True)
    # Bản mã hoá của v0.1.1, giữ 7 ngày sau khi chuyển vào kho rồi tự xoá (monitor/moving.py).
    sealed_auth = models.TextField(blank=True)
    sealed_priv = models.TextField(blank=True)
    sealed_community = models.TextField(blank=True)
    changed_at = models.DateTimeField("đổi lần cuối", default=timezone.now)
    # Kho được khôi phục mà thiếu bộ này. Phải nhập lại mật khẩu.
    is_lost = models.BooleanField("mất mật khẩu", default=False)

    LABELS = {
        "auth": "Authentication password",
        "priv": "Privacy password",
        "community": "Community",
    }
    SECRETS = tuple(LABELS)

    class Meta:
        verbose_name = "bộ mật khẩu SNMP"
        verbose_name_plural = "bộ mật khẩu SNMP"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="snmp_account_name_unique")]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("snmp-sua", args=[self.pk])

    @property
    def label(self):
        return f"{self.name}, {self.get_version_display()}"

    @property
    def is_v3(self):
        return self.version == self.Version.V3

    @property
    def export_name(self):
        """Tên trong cấu hình của snmp_exporter. Tên người dùng đặt thì có dấu, đổi được."""
        return f"bo_{self.pk.hex}"

    @property
    def names(self):
        return ("auth", "priv") if self.is_v3 else ("community",)

    def path(self, name):
        return f"snmp/{self.pk}/{name}"

    def has(self, name):
        return bool(getattr(self, f"{name}_at") or getattr(self, f"sealed_{name}"))

    def set_secret(self, name, value):
        """Cất vào kho ngay, người gọi tự save()."""
        if value:
            vault().put(self.path(name), value)
        elif getattr(self, f"{name}_at"):
            vault().drop(self.path(name))
        now = timezone.now()
        setattr(self, f"{name}_at", now if value else None)
        setattr(self, f"sealed_{name}", "")
        self.changed_at, self.is_lost = now, False

    def old_secret(self, name):
        text = getattr(self, f"sealed_{name}")
        return unseal(text, f"{self.pk}:{name}", SNMP_KEY).decode() if text else ""

    def secret(self, name):
        """Chỉ container canh-bao, cong đọc được. Trong 7 ngày đầu, kho lỗi thì dùng bản cũ."""
        old = getattr(self, f"sealed_{name}")
        if getattr(self, f"{name}_at"):
            try:
                value = vault().get(self.path(name))
            except VaultProblem:
                if not old:
                    raise
            else:
                if value is not None:
                    return value
                if not old:
                    raise SecretLost
        return self.old_secret(name)

    @property
    def is_broken(self):
        """Không lấy lại được mật khẩu, thường do khôi phục sang máy mới. Phải nhập lại."""
        if self.is_lost:
            return True
        try:
            for name in self.SECRETS:
                if not getattr(self, f"{name}_at"):
                    self.old_secret(name)
        except SealBroken:
            return True
        return False


class MonitorQuerySet(models.QuerySet):
    def running(self):
        """Thiết bị đang được giám sát thật: đã bật, còn dùng, có IP để hỏi."""
        return self.filter(is_on=True, device__is_active=True, device__mgmt_ip__isnull=False)


@audited()
class Monitor(models.Model):
    """Khai báo giám sát của một thiết bị."""

    class Method(models.TextChoices):
        AGENT = "agent", "Agent"
        SNMP3 = "snmp3", "SNMPv3"
        SNMP2 = "snmp2", "SNMP v2c"
        PING = "ping", "Chỉ kiểm tra kết nối"

    class Pace(models.TextChoices):
        """Thời gian chờ, số lần thử lại của từng mức nằm ở pace.py, snmp.yml."""

        FAST = "fast", "Nhanh, 30 giây một lần"
        NORMAL = "normal", "Thường, 60 giây một lần"
        PATIENT = "patient", "Kiên nhẫn, 90 giây một lần"

    class PingEvery(models.IntegerChoices):
        AUTO = 0, "Tự động"
        FAST = 10, "10 giây một lần"
        NORMAL = 30, "30 giây một lần"

    device = models.OneToOneField(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, related_name="monitor"
    )
    is_on = models.BooleanField("đang giám sát", default=True)
    profile = models.CharField(
        "loại số liệu", max_length=20, choices=Profile.choices, default=Profile.OTHER
    )
    method = models.CharField(
        "cách lấy số liệu", max_length=10, choices=Method.choices, default=Method.PING
    )
    account = models.ForeignKey(
        SnmpAccount,
        verbose_name="bộ mật khẩu SNMP",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="monitors",
    )
    is_gateway = models.BooleanField("thiết bị cửa ngõ của địa điểm", default=False)
    ping_every = models.PositiveSmallIntegerField(
        "kiểm tra kết nối", choices=PingEvery.choices, default=PingEvery.AUTO, db_default=0
    )
    pace = models.CharField(
        "đọc số liệu", max_length=10, choices=Pace.choices, default=Pace.NORMAL, db_default="normal"
    )

    objects = MonitorQuerySet.as_manager()

    class Meta:
        verbose_name = "giám sát"
        verbose_name_plural = "giám sát"

    def __str__(self):
        return self.device.name

    @property
    def uses_agent(self):
        return self.method == self.Method.AGENT and self.profile in WITH_AGENT


class AgentAuthority(models.Model):
    """Nơi cấp chứng chỉ cho agent, chỉ có một dòng. Khoá riêng lưu dạng đã mã hoá."""

    certificate = models.TextField()
    sealed_key = models.TextField()
    client_certificate = models.TextField()
    sealed_client_key = models.TextField()
    created_at = models.DateTimeField()

    def __str__(self):
        return "Nơi cấp chứng chỉ cho agent"


@audited()
class AgentCertificate(models.Model):
    """Lần gần nhất tải bộ cài agent của một máy."""

    device = models.OneToOneField(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, related_name="agent_certificate"
    )
    address = models.GenericIPAddressField("IP trong chứng chỉ")
    issued_at = models.DateTimeField("ngày tải bộ cài")
    expires_on = models.DateField("hết hạn")

    class Meta:
        verbose_name = "bộ cài agent"
        verbose_name_plural = "bộ cài agent"

    def __str__(self):
        return self.device.name


class DhcpPool(models.Model):
    """DHCP server trên router, tường lửa, đọc từ bản cấu hình mới nhất (configs/runner.py).

    MikroTik không cho biết dải rộng bao nhiêu, FortiGate chỉ cho số thứ tự, nên phải lấy ở đây.
    """

    device = models.OneToOneField(
        Device, on_delete=models.CASCADE, primary_key=True, related_name="dhcp_pool"
    )
    # Tổng số địa chỉ cấp được. Trống là không cần, ví dụ FortiGate đã trả sẵn phần trăm.
    size = models.PositiveBigIntegerField(null=True, blank=True)
    # {số thứ tự hoặc tên: tên hiện trên trang}
    names = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"DHCP của {self.device}"


@audited(ignore=("widgets", "position"))
class Dashboard(models.Model):
    """Một trang biểu đồ của một tài khoản. Nội dung widgets do dashboards.py quản lý."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="tài khoản",
        on_delete=models.CASCADE,
        related_name="dashboards",
    )
    name = models.CharField("tên trang", max_length=60)
    position = models.PositiveSmallIntegerField(default=0)
    widgets = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "trang tổng quan"
        verbose_name_plural = "trang tổng quan"
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint("owner", Lower("name"), name="dashboard_name_unique")
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("tong-quan-xem", args=[self.pk])
