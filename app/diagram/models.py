import re

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device, Site
from ipam.models import Vlan

# Cisco ghi Gi1/0/1 ở chỗ này, GigabitEthernet1/0/1 ở chỗ khác. So hai tên thì đưa về dạng ngắn.
SHORT_PORT = (
    ("tengigabitethernet", "te"),
    ("twentyfivegige", "twe"),
    ("gigabitethernet", "gi"),
    ("fastethernet", "fa"),
    ("ethernet", "eth"),
)


def port_key(name):
    text = re.sub(r"\s+", "", name).lower()
    for long, short in SHORT_PORT:
        if text.startswith(long):
            return short + text[len(long) :]
    return text


class LinkQuerySet(models.QuerySet):
    def shown(self):
        """Đường nối giữa hai thiết bị đang dùng. Thiết bị ngừng dùng thì tạm ẩn, không xoá."""
        return self.filter(a__is_active=True, b__is_active=True)

    def of_device(self, device):
        return self.filter(Q(a=device) | Q(b=device))


@audited(ignore=("confirmed_at",))
class Link(models.Model):
    """Một sợi dây hoặc một đường VPN giữa hai thiết bị."""

    class Kind(models.TextChoices):
        COPPER = "copper", "Cáp mạng"
        FIBER = "fiber", "Cáp quang"
        WIRELESS = "wireless", "Không dây"
        VPN = "vpn", "VPN"

    class Source(models.TextChoices):
        MANUAL = "manual", "Khai tay"
        LLDP = "lldp", "LLDP"
        # Mới có trên sơ đồ, chưa nối dây thật. Xác nhận hoặc sửa tay thì thành Khai tay.
        AI = "ai", "AI gợi ý"

    a = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.PROTECT, related_name="links_a"
    )
    a_port = models.CharField("cổng", max_length=60, blank=True)
    b = models.ForeignKey(
        Device, verbose_name="nối tới", on_delete=models.PROTECT, related_name="links_b"
    )
    b_port = models.CharField("cổng đầu kia", max_length=60, blank=True)
    kind = models.CharField("loại", max_length=10, choices=Kind.choices, default=Kind.COPPER)
    note = models.CharField("ghi chú", max_length=255, blank=True)
    source = models.CharField(
        "nguồn", max_length=10, choices=Source.choices, default=Source.MANUAL, editable=False
    )
    needs_check = models.BooleanField("cần xác nhận lại", default=False, editable=False)
    confirmed_at = models.DateTimeField(default=timezone.now, editable=False)

    objects = LinkQuerySet.as_manager()

    class Meta:
        verbose_name = "đường nối"
        verbose_name_plural = "đường nối"
        ordering = ["a__name", "a_port", "id"]
        constraints = [
            models.CheckConstraint(name="link_two_devices", condition=~Q(a=F("b"))),
        ]

    def __str__(self):
        return f"{self.end(self.a, self.a_port)} với {self.end(self.b, self.b_port)}"

    def confirm(self):
        """Người dùng nói đường nối này đúng với thực tế."""
        self.needs_check, self.confirmed_at = False, timezone.now()
        if self.source == self.Source.AI:
            self.source, self.note = self.Source.MANUAL, ""

    @staticmethod
    def end(device, port):
        return f"{device} cổng {port}" if port else str(device)

    @property
    def ports_text(self):
        return " – ".join(port for port in (self.a_port, self.b_port) if port)

    def other(self, device_id):
        """Nhìn từ một đầu: (cổng của mình, thiết bị kia, cổng bên kia)."""
        if self.a_id == device_id:
            return self.a_port, self.b, self.b_port
        return self.b_port, self.a, self.a_port


@audited()
class InternetLine(models.Model):
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị nhận đường truyền",
        on_delete=models.PROTECT,
        related_name="internet_lines",
    )
    port = models.CharField("cổng", max_length=60, blank=True)
    name = models.CharField("tên đường truyền", max_length=60)
    speed = models.CharField("băng thông", max_length=60, blank=True)
    note = models.CharField("ghi chú", max_length=255, blank=True)

    class Meta:
        verbose_name = "đường Internet"
        verbose_name_plural = "đường Internet"
        ordering = ["device__name", "name"]
        constraints = [
            models.UniqueConstraint("device", Lower("name"), name="internet_line_once"),
        ]

    def __str__(self):
        return f"{self.name} của {self.device}"


class Spot(models.Model):
    """Vị trí một ô trên một sơ đồ. Chỉ là bố cục nên không ghi nhật ký kiểm toán."""

    diagram = models.CharField(max_length=30)
    node = models.CharField(max_length=30)
    x = models.IntegerField()
    y = models.IntegerField()

    class Meta:
        verbose_name = "vị trí trên sơ đồ"
        verbose_name_plural = "vị trí trên sơ đồ"
        constraints = [models.UniqueConstraint(fields=["diagram", "node"], name="spot_once")]

    def __str__(self):
        return f"{self.diagram}, {self.node}"


class Neighbour(models.Model):
    """Thiết bị bên cạnh do LLDP báo. Chỉ là gợi ý, người dùng xác nhận mới thành đường nối."""

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="neighbours")
    port = models.CharField(max_length=100)
    name = models.CharField(max_length=255, blank=True)
    other_port = models.CharField(max_length=100, blank=True)
    address = models.GenericIPAddressField(null=True, blank=True)
    seen_at = models.DateTimeField()
    is_ignored = models.BooleanField(default=False)

    class Meta:
        verbose_name = "gợi ý LLDP"
        verbose_name_plural = "gợi ý LLDP"
        ordering = ["device__name", "port"]
        constraints = [
            models.UniqueConstraint(
                fields=["device", "port", "name", "other_port"], name="neighbour_once"
            )
        ]

    def __str__(self):
        return f"{self.device} cổng {self.port} với {self.name or self.address}"


class LldpRead(models.Model):
    """Lần đọc LLDP gần nhất của một thiết bị."""

    device = models.OneToOneField(Device, on_delete=models.CASCADE, related_name="lldp_read")
    at = models.DateTimeField()
    problem = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "lần đọc LLDP"
        verbose_name_plural = "lần đọc LLDP"

    def __str__(self):
        return f"{self.device}, {self.at:%d/%m/%Y}"


@audited()
class ServerRole(models.Model):
    """Máy chủ làm việc gì, máy ảo chạy trên máy nào, backup về đâu."""

    device = models.OneToOneField(Device, on_delete=models.CASCADE, related_name="server_role")
    role = models.CharField("vai trò, dịch vụ", max_length=150, blank=True)
    host = models.ForeignKey(
        Device,
        verbose_name="chạy trên",
        on_delete=models.PROTECT,
        related_name="guests",
        null=True,
        blank=True,
    )
    backup_to = models.ForeignKey(
        Device,
        verbose_name="backup về",
        on_delete=models.PROTECT,
        related_name="protects",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "vai trò máy chủ"
        verbose_name_plural = "vai trò máy chủ"
        constraints = [
            models.CheckConstraint(
                name="role_not_on_itself",
                condition=(Q(host=None) | ~Q(host=F("device")))
                & (Q(backup_to=None) | ~Q(backup_to=F("device"))),
            )
        ]

    def __str__(self):
        return self.device.name


@audited()
class BackupCopy(models.Model):
    """Bản sao nữa của kho backup trên NAS, ví dụ NAS thứ hai, ổ USB, lưu trữ đám mây."""

    nas = models.ForeignKey(
        Device, verbose_name="chép từ", on_delete=models.PROTECT, related_name="backup_copies"
    )
    name = models.CharField("bản sao nằm ở", max_length=100)
    is_offsite = models.BooleanField("nằm ngoài địa điểm này", default=False)
    note = models.CharField("ghi chú", max_length=255, blank=True)

    class Meta:
        verbose_name = "bản sao backup"
        verbose_name_plural = "bản sao backup"
        ordering = ["nas__name", "name"]
        constraints = [models.UniqueConstraint("nas", Lower("name"), name="backup_copy_once")]

    def __str__(self):
        return f"{self.name}, chép từ {self.nas}"


@audited()
class Zone(models.Model):
    class Trust(models.TextChoices):
        OUTSIDE = "outside", "Bên ngoài, không tin cậy"
        PUBLIC = "public", "DMZ, có dịch vụ mở ra ngoài"
        GUEST = "guest", "Khách"
        USER = "user", "Người dùng"
        CORE = "core", "Máy chủ, quản trị"

    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.PROTECT, related_name="zones"
    )
    name = models.CharField("tên vùng", max_length=60)
    trust = models.CharField("mức tin cậy", max_length=10, choices=Trust.choices)
    text = models.CharField("có gì trong vùng", max_length=150, blank=True)
    vlans = models.ManyToManyField(Vlan, verbose_name="VLAN", related_name="zones", blank=True)

    class Meta:
        verbose_name = "vùng an ninh"
        verbose_name_plural = "vùng an ninh"
        ordering = ["site__name", "id"]
        constraints = [models.UniqueConstraint("site", Lower("name"), name="zone_name_unique")]

    def __str__(self):
        return self.name


class ZonePair(models.Model):
    source = models.ForeignKey(
        Zone, verbose_name="từ vùng", on_delete=models.CASCADE, related_name="%(class)ss_out"
    )
    target = models.ForeignKey(
        Zone, verbose_name="tới vùng", on_delete=models.CASCADE, related_name="%(class)ss_in"
    )
    services = models.CharField("dịch vụ, cổng", max_length=150, blank=True)

    class Meta:
        abstract = True


@audited()
class ZoneRule(ZonePair):
    """Chính sách đã định: chiều này được mở hay phải chặn. Mỗi chiều một dòng."""

    is_allowed = models.BooleanField("cho phép", default=True)

    class Meta:
        verbose_name = "quy định giữa hai vùng"
        verbose_name_plural = "quy định giữa hai vùng"
        ordering = ["source_id", "target_id"]
        constraints = [
            models.UniqueConstraint(fields=["source", "target"], name="zone_rule_once"),
            models.CheckConstraint(name="zone_rule_two", condition=~Q(source=F("target"))),
        ]

    def __str__(self):
        return f"{self.source} tới {self.target}"


@audited()
class OpenPolicy(ZonePair):
    """Policy đang mở trên tường lửa, khai lại ở đây để so với quy định."""

    name = models.CharField("tên policy", max_length=100)
    reason = models.CharField("lý do giữ khi khác quy định", max_length=255, blank=True)

    class Meta:
        verbose_name = "policy đang mở"
        verbose_name_plural = "policy đang mở"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(name="open_policy_two", condition=~Q(source=F("target"))),
        ]

    def __str__(self):
        return self.name


def diagram_url(site):
    return f"{reverse('so-do')}?dia-diem={site.pk}"
