import uuid
from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device
from vault.client import SecretLost, vault


@audited(ignore=("is_lost",), secret=("changed_at",))
class DeviceAccount(models.Model):
    """Tài khoản EveSystem dùng trên thiết bị. Mật khẩu chỉ nằm trong kho OpenBao."""

    class Purpose(models.TextChoices):
        ADMIN = "admin", "Quản trị"
        READ = "read", "Đọc cấu hình"
        BACKUP = "backup", "Backup"

    class Kind(models.TextChoices):
        PASSWORD = "password", "Mật khẩu"
        KEY = "key", "Khoá SSH"
        ASK = "ask", "Hỏi mỗi lần, không lưu"

    class Platform(models.TextChoices):
        """Tên trùng tên loại thiết bị của Netmiko."""

        MIKROTIK = "mikrotik_routeros", "MikroTik RouterOS"
        FORTIGATE = "fortinet", "FortiGate"
        CISCO_IOS = "cisco_ios", "Cisco IOS, IOS XE"
        CISCO_SB = "cisco_s300", "Cisco Business, SG, CBS"
        ARUBA_SWITCH = "aruba_osswitch", "Aruba, HP (ArubaOS-Switch)"
        ARUBA_CX = "aruba_aoscx", "Aruba CX"
        RUIJIE = "ruijie_os", "Ruijie RGOS"
        LINUX = "linux", "Linux"
        WINDOWS = "windows", "Windows Server"
        ESXI = "esxi", "VMware ESXi"

    class Protocol(models.TextChoices):
        SSH = "ssh", "SSH"
        RDP = "rdp", "Remote Desktop"
        # Chỉ để EveSystem tự đọc, không mở phiên cho người dùng.
        API = "api", "WinRM, vSphere API"
        # Chỉ dùng cho phiên. Người dùng tự đăng nhập trên trang nên không có tài khoản loại này.
        WEB = "web", "Trang quản trị"

    # EveSystem tự đăng nhập, không cần có người mở phiên. Có cả hai thì backup dùng BACKUP.
    AUTOMATIC = (Purpose.BACKUP, Purpose.READ)
    PORTS = {Protocol.SSH: 22, Protocol.RDP: 3389}
    # Các loại đọc qua HTTPS, không qua SSH.
    API_PORTS = {Platform.WINDOWS: 5986, Platform.ESXI: 443}

    # Tên từng phần bí mật trong kho, tên hiện trên màn hình.
    LABELS = {"password": "Mật khẩu", "key": "Khoá SSH", "enable": "Enable password"}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.PROTECT, related_name="accounts"
    )
    purpose = models.CharField(
        "dùng để", max_length=10, choices=Purpose.choices, default=Purpose.READ
    )
    username = models.CharField("tên đăng nhập trên thiết bị", max_length=64)
    kind = models.CharField(
        "cách đăng nhập", max_length=10, choices=Kind.choices, default=Kind.PASSWORD
    )
    has_enable = models.BooleanField("có enable password", default=False)
    protocol = models.CharField(
        "kết nối bằng", max_length=3, choices=Protocol.choices, default=Protocol.SSH
    )
    port = models.PositiveIntegerField(
        "cổng", default=22, validators=[MinValueValidator(1), MaxValueValidator(65535)]
    )
    old_crypto = models.BooleanField("cho phép thuật toán cũ", default=False)
    # Bốn cột dưới chỉ dùng cho hai loại EveSystem tự đăng nhập. platform rỗng là không tự backup.
    platform = models.CharField(
        "tự backup cấu hình", max_length=20, choices=Platform.choices, blank=True
    )
    files = models.TextField("file cần lưu", max_length=2000, blank=True)
    # SHA-256 của chứng chỉ, chỉ loại đọc qua HTTPS dùng.
    mark = models.CharField("vân tay chứng chỉ", max_length=64, blank=True)
    reads_arp = models.BooleanField("đọc bảng ARP", default=False)
    changed_at = models.DateTimeField("mật khẩu", default=timezone.now)
    # Kho được khôi phục mà thiếu mục này. Phải nhập lại mật khẩu.
    is_lost = models.BooleanField("mất mật khẩu", default=False)

    class Meta:
        verbose_name = "tài khoản thiết bị"
        verbose_name_plural = "tài khoản thiết bị"
        ordering = ["purpose"]
        constraints = [
            models.UniqueConstraint(fields=["device", "purpose"], name="device_account_unique")
        ]

    def __str__(self):
        return f"{self.username} trên {self.device}"

    def get_absolute_url(self):
        return reverse("tai-khoan-tb-sua", args=[self.device_id, self.pk])

    @property
    def is_automatic(self):
        return self.purpose in self.AUTOMATIC

    @property
    def names(self):
        """Các phần bí mật đang có trong kho."""
        main = [] if self.kind == self.Kind.ASK else [self.kind]
        return [*main, "enable"] if self.has_enable else main

    def path(self, name):
        """Có loại tài khoản trong đường dẫn để kho cấp được quyền chỉ đọc loại Đọc cấu hình."""
        return f"thiet-bi/{self.device_id}/{self.purpose}/{name}"

    def secret(self, name):
        """Chỉ container cong đọc được."""
        value = vault().get(self.path(name))
        if value is None:
            raise SecretLost
        return value


PROOF_NAMES = {
    DeviceAccount.Protocol.SSH: "khoá máy chủ SSH",
    DeviceAccount.Protocol.RDP: "chứng chỉ RDP",
    DeviceAccount.Protocol.WEB: "chứng chỉ trang quản trị",
}


class HostKey(models.Model):
    """Khoá máy chủ SSH, chứng chỉ RDP, trang quản trị đã có người so rồi xác nhận.

    Đổi thì không nối nữa.

    Nhật ký kiểm toán do gateway, views ghi vì người xác nhận đang ở trong WebSocket.
    """

    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, related_name="host_keys"
    )
    port = models.PositiveIntegerField("cổng")
    protocol = models.CharField(
        max_length=3, choices=DeviceAccount.Protocol.choices, default=DeviceAccount.Protocol.SSH
    )
    kind = models.CharField("loại khoá", max_length=64)
    fingerprint = models.CharField("dấu vân tay", max_length=128)
    # Khoá lạ vừa gặp, chờ Super Admin xem. Rỗng là không có gì bất thường.
    refused = models.CharField("khoá lạ", max_length=128, blank=True)
    refused_at = models.DateTimeField("gặp khoá lạ lúc", null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người xác nhận",
        on_delete=models.PROTECT,
        related_name="+",
    )
    confirmed_at = models.DateTimeField("xác nhận lúc", default=timezone.now)

    class Meta:
        verbose_name = "khoá máy chủ"
        verbose_name_plural = "khoá máy chủ"
        ordering = ["port"]
        constraints = [models.UniqueConstraint(fields=["device", "port"], name="host_key_unique")]

    def __str__(self):
        return f"{self.device}, cổng {self.port}"

    @property
    def name(self):
        return PROOF_NAMES[self.protocol]


class SessionQuerySet(models.QuerySet):
    def live(self):
        return self.filter(started_at__isnull=False, ended_at__isnull=True)


class Session(models.Model):
    """Một phiên kết nối tới thiết bị. Lưu lâu dài, bản ghi nội dung chỉ giữ 90 ngày."""

    Kind = DeviceAccount.Protocol

    class Reason(models.TextChoices):
        TASK = "viec", "Xử lý một việc trong Sổ việc"
        CHANGE = "phieu", "Làm theo phiếu thay đổi"
        ROUTINE = "dinh-ky", "Kiểm tra định kỳ"
        OTHER = "khac", "Lý do khác"

    # Bấm Mở SSH xong thì trang phiên phải nối trong thời gian này.
    OPEN_WITHIN = timedelta(minutes=2)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.PROTECT, related_name="sessions"
    )
    account = models.ForeignKey(DeviceAccount, on_delete=models.SET_NULL, null=True)
    # Giữ tên tại lúc mở, về sau sửa hoặc xoá tài khoản thì lịch sử không đổi.
    username = models.CharField("tài khoản trên thiết bị", max_length=64)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người mở",
        on_delete=models.PROTECT,
        related_name="+",
    )
    kind = models.CharField(
        "loại",
        max_length=10,
        choices=DeviceAccount.Protocol.choices,
        default=DeviceAccount.Protocol.SSH,
    )
    reason = models.CharField("lý do", max_length=10, choices=Reason.choices)
    reason_text = models.CharField("ghi rõ lý do", max_length=200, blank=True)
    task = models.ForeignKey(
        "work.Task",
        verbose_name="việc",
        on_delete=models.PROTECT,
        related_name="sessions",
        null=True,
        blank=True,
    )
    change = models.ForeignKey(
        "changes.Change",
        verbose_name="phiếu thay đổi",
        on_delete=models.PROTECT,
        related_name="sessions",
        null=True,
        blank=True,
    )
    ip = models.GenericIPAddressField("mở từ địa chỉ", null=True)
    asked_at = models.DateTimeField("yêu cầu lúc", default=timezone.now)
    started_at = models.DateTimeField("bắt đầu", null=True)
    # Lúc vào được thiết bị. Trước đó phiên còn chờ backup, xác nhận khoá, nên chưa sửa được gì.
    entered_at = models.DateTimeField("vào thiết bị", null=True)
    ended_at = models.DateTimeField("kết thúc", null=True)
    end_reason = models.CharField("kết thúc vì", max_length=200, blank=True)
    stop_asked = models.BooleanField(default=False)
    # Chỉ phiên trang quản trị.
    web_port = models.PositiveIntegerField("cổng trang quản trị", null=True)
    is_plain = models.BooleanField("không mã hoá", default=False)
    # Backup trước phiên bị lỗi mà vẫn phải vào. Rỗng là phiên thường.
    emergency = models.CharField("lý do mở khẩn cấp", max_length=300, blank=True)
    # Chép, dán giữa máy mình với thiết bị. Dòng lệnh SSH nằm sẵn trong trang nên không chặn được.
    can_copy = models.BooleanField("được chép, dán", default=True)
    # Bản ghi đã xoá vì quá hạn thì về lại False.
    has_recording = models.BooleanField(default=False)

    objects = SessionQuerySet.as_manager()

    class Meta:
        verbose_name = "phiên kết nối"
        verbose_name_plural = "phiên kết nối"
        ordering = ["-asked_at"]
        indexes = [models.Index(fields=["-asked_at"], name="session_newest")]

    def __str__(self):
        return f"{self.get_kind_display()} tới {self.device}"

    def get_absolute_url(self):
        return reverse("phien-mo", args=[self.pk])

    @property
    def proof_name(self):
        return PROOF_NAMES[self.kind]

    @property
    def port(self):
        """None khi tài khoản dùng cho phiên này vừa bị xoá."""
        return self.web_port or (self.account and self.account.port)

    @property
    def web_address(self):
        kind = "http" if self.is_plain else "https"
        return f"{kind}://{self.device.mgmt_ip}:{self.web_port}/"

    @property
    def is_live(self):
        return self.started_at is not None and self.ended_at is None

    @property
    def can_open(self):
        return self.started_at is None and timezone.now() - self.asked_at < self.OPEN_WITHIN

    @property
    def why(self):
        if self.change_id:
            return f"Phiếu {self.change}"
        if self.task_id:
            return f"Việc: {self.task.title}"
        return self.reason_text or self.get_reason_display()

    @property
    def lasted_seconds(self):
        return (self.ended_at - self.started_at).total_seconds() if self.ended_at else 0


@audited()
class ConnectSettings(models.Model):
    """Một dòng duy nhất."""

    class Ask(models.TextChoices):
        FIRST = "dau", "Phiên đầu tiên, có hiệu lực 15 phút cho các phiên sau"
        ALWAYS = "moi", "Mọi phiên"

    ask = models.CharField(
        "hỏi lại MFA, Face ID", max_length=3, choices=Ask.choices, default=Ask.FIRST
    )

    class Meta:
        verbose_name = "cài đặt kết nối thiết bị"
        verbose_name_plural = "cài đặt kết nối thiết bị"

    def __str__(self):
        return "kết nối thiết bị"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)
