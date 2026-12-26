import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import IntegerRangeField, RangeOperators
from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
    URLValidator,
)
from django.db import models, transaction
from django.db.models import F, Func, Q
from django.db.models.functions import Lower, Upper
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from core.find import bare, has, has_label, words

WARRANTY_SOON = timedelta(days=60)
# Tên máy trong mạng nội bộ, ví dụ https://nas:5001. Django chỉ nhận tên có dấu chấm.
SHORT_HOST = re.compile(
    r"(https?://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?=[:/?#]|\Z)", re.IGNORECASE
)


def check_web_url(value):
    if not value.lower().startswith(("http://", "https://")):
        raise ValidationError("Địa chỉ phải bắt đầu bằng http:// hoặc https://")
    host = re.split(r"[/?#]", value.split("://", 1)[1])[0]
    if "@" in host:
        raise ValidationError("Không ghi tài khoản, mật khẩu vào địa chỉ")
    message = "Địa chỉ chưa đúng. Ví dụ: https://10.10.0.1:8443 hoặc https://nas:5001"
    URLValidator(schemes=["http", "https"], message=message)(
        SHORT_HOST.sub(r"\1.lan", value, count=1)
    )


CODE_HELP = "Từ 2 tới 6 chữ không dấu hoặc số, ví dụ HQ, HN, CT2"


def code_for(name, taken):
    """Mã gợi ý theo chữ đầu của tên: Chi nhánh Hà Nội thành HN. Trùng thì thêm số."""
    letters = bare(re.sub(r"^(chi nhánh|văn phòng|địa điểm)\s+", "", name.strip().lower()))
    parts = re.findall(r"[a-z0-9]+", letters) or ["cn"]
    base = "".join(part[0] for part in parts) if len(parts) > 1 else parts[0][:2]
    base = (base.upper() + "X")[: max(2, min(4, len(base)))]
    return next(
        code
        for number in range(1, 10_000)
        if (code := f"{base}{number if number > 1 else ''}") not in taken
    )


@audited()
class Site(models.Model):
    name = models.CharField("tên địa điểm", max_length=100)
    # Hiện ở bảng, thẻ, chỗ không đủ rộng cho cả tên. Lưu chữ hoa.
    code = models.CharField(
        "mã ngắn", max_length=6, validators=[RegexValidator(r"^[A-Z0-9]{2,6}$", CODE_HELP)]
    )
    address = models.CharField("địa chỉ", max_length=255, blank=True)
    note = models.TextField("ghi chú", max_length=2000, blank=True)

    class Meta:
        verbose_name = "địa điểm"
        verbose_name_plural = "địa điểm"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(Lower("name"), name="site_name_unique"),
            models.UniqueConstraint("code", name="site_code_unique"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = code_for(self.name, set(Site.objects.values_list("code", flat=True)))
        super().save(*args, **kwargs)


class Units(Func):
    """Các U thiết bị chiếm trong tủ, để PostgreSQL so chồng lấn."""

    function = "int4range"
    output_field = IntegerRangeField()


@audited()
class Rack(models.Model):
    MAX_UNITS = 60

    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.PROTECT, related_name="racks"
    )
    name = models.CharField("tên tủ", max_length=50)
    room = models.CharField("phòng", max_length=100, blank=True)
    units = models.PositiveSmallIntegerField(
        "số U",
        default=42,
        validators=[MinValueValidator(1), MaxValueValidator(MAX_UNITS)],
    )
    note = models.TextField("ghi chú", max_length=2000, blank=True)

    class Meta:
        verbose_name = "tủ rack"
        verbose_name_plural = "tủ rack"
        ordering = ["site__name", "name"]
        constraints = [
            models.UniqueConstraint("site", Lower("name"), name="rack_name_unique"),
        ]

    def __str__(self):
        return self.name


class DeviceQuerySet(models.QuerySet):
    def search(self, text):
        """Mỗi từ phải có ở ít nhất một trường, vì vậy gõ "forti truso" vẫn tìm ra."""
        found = self
        fields = (
            "name",
            "asset_code",
            "vendor",
            "model",
            "serial",
            "mgmt_ip",
            "site__name",
            "place",
            "holder",
            "rack__name",
            "rack__room",
            "parent__name",
        )
        for word in words(text):
            found = found.filter(has(fields, word) | has_label("kind", Device.Kind.choices, word))
        return found

    def warranty(self, state, today=None):
        today = today or timezone.localdate()
        if state == "het":
            return self.filter(warranty_until__lt=today)
        if state == "sap":
            return self.filter(warranty_until__range=(today, today + WARRANTY_SOON))
        return self


@audited()
class Device(models.Model):
    class Kind(models.TextChoices):
        FIREWALL = "firewall", "Tường lửa"
        ROUTER = "router", "Router"
        SWITCH = "switch", "Switch"
        WIFI = "wifi", "Wi-Fi"
        SERVER = "server", "Máy chủ"
        VM = "vm", "Máy ảo"
        STORAGE = "storage", "Lưu trữ"
        UPS = "ups", "Bộ lưu điện"
        CAMERA = "camera", "Camera"
        PRINTER = "printer", "Máy in"
        MODULE = "module", "Module"
        OTHER = "other", "Khác"

    # Sửa cấu hình sai thì mất mạng, nên trước khi vào phải có bản backup.
    NETWORK = (Kind.FIREWALL, Kind.ROUTER, Kind.SWITCH, Kind.WIFI)

    class Importance(models.TextChoices):
        HIGH = "cao", "Quan trọng"
        LOW = "thuong", "Thường"

    name = models.CharField("tên thiết bị", max_length=100)
    asset_code = models.CharField("mã tài sản", max_length=30, blank=True)
    kind = models.CharField("loại", max_length=20, choices=Kind.choices)
    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.PROTECT, related_name="devices"
    )
    place = models.CharField("vị trí đặt", max_length=150, blank=True)
    rack = models.ForeignKey(
        Rack,
        verbose_name="tủ rack",
        on_delete=models.PROTECT,
        related_name="devices",
        null=True,
        blank=True,
    )
    rack_unit = models.PositiveSmallIntegerField(
        "U thấp nhất", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    rack_height = models.PositiveSmallIntegerField(
        "số U chiếm",
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(Rack.MAX_UNITS)],
    )
    # Module rời là một thiết bị có mã riêng, luôn ở cùng địa điểm với thiết bị chính.
    parent = models.ForeignKey(
        "self",
        verbose_name="gắn vào",
        on_delete=models.PROTECT,
        related_name="modules",
        null=True,
        blank=True,
    )
    # Trống là theo loại thiết bị, xem alerts/thresholds.py.
    importance = models.CharField(
        "mức quan trọng", max_length=10, choices=Importance.choices, blank=True, db_default=""
    )
    holder = models.CharField("người giữ", max_length=100, blank=True)
    vendor = models.CharField("hãng", max_length=100, blank=True)
    model = models.CharField("model", max_length=100, blank=True)
    serial = models.CharField("serial", max_length=100, blank=True)
    firmware = models.CharField("firmware", max_length=100, blank=True)
    mgmt_ip = models.GenericIPAddressField("IP quản trị", null=True, blank=True)
    mgmt_url = models.CharField(
        "trang quản trị",
        max_length=255,
        blank=True,
        validators=[check_web_url],
    )
    warranty_until = models.DateField("bảo hành tới", null=True, blank=True)
    note = models.TextField("ghi chú", max_length=2000, blank=True)
    is_active = models.BooleanField("đang dùng", default=True)

    objects = DeviceQuerySet.as_manager()

    class Meta:
        verbose_name = "thiết bị"
        verbose_name_plural = "thiết bị"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(Lower("name"), name="device_name_unique"),
            models.UniqueConstraint(
                Upper("asset_code"), name="device_code_unique", condition=~Q(asset_code="")
            ),
            models.CheckConstraint(
                name="device_unit_needs_rack",
                condition=Q(rack_unit__isnull=True) | Q(rack__isnull=False),
            ),
            models.CheckConstraint(
                name="device_module_no_rack",
                condition=Q(parent__isnull=True) | Q(rack__isnull=True),
            ),
            models.CheckConstraint(
                name="device_not_in_itself", condition=Q(parent__isnull=True) | ~Q(parent=F("id"))
            ),
            ExclusionConstraint(
                name="device_unit_taken",
                expressions=[
                    ("rack", RangeOperators.EQUAL),
                    (
                        Units(F("rack_unit"), F("rack_unit") + F("rack_height")),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                # Thiết bị ngừng dùng đã tháo khỏi tủ nên nhả chỗ.
                condition=Q(is_active=True, rack_unit__isnull=False),
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.rack_id:
                # Hai người cùng xếp vào một chỗ thì chờ nhau, không khoá chéo nhau.
                Rack.objects.select_for_update().filter(pk=self.rack_id).first()
            super().save(*args, **kwargs)
            if not self.asset_code:
                self.asset_code = self._free_code()
                Device.objects.filter(pk=self.pk).update(asset_code=self.asset_code)
            # Chuyển thiết bị chính thì module đi theo.
            for module in self.modules.exclude(site=self.site_id):
                module.site = self.site
                module.save()

    def get_absolute_url(self):
        return reverse("thiet-bi-chi-tiet", args=[self.pk])

    def validate_constraints(self, exclude=None):
        # Django báo lỗi khi biểu mẫu không có cột is_active mà ràng buộc chỗ trong tủ có dùng.
        # Biểu mẫu tự kiểm tra chỗ trong tủ để nêu được tên thiết bị đang chiếm.
        super().validate_constraints(exclude={*(exclude or ()), "rack"})

    def _free_code(self):
        code = base = f"TB-{self.pk:04d}"
        number = 1
        while Device.objects.filter(asset_code__iexact=code).exists():
            number += 1
            code = f"{base}-{number}"
        return code

    @property
    def top_unit(self):
        return self.rack_unit + self.rack_height - 1 if self.rack_unit else None

    @property
    def units_text(self):
        if not self.rack_unit:
            return ""
        if self.rack_height == 1:
            return f"U{self.rack_unit}"
        return f"U{self.rack_unit} tới U{self.top_unit}"

    @property
    def location(self):
        """Vị trí lắp đặt, ví dụ: Phòng máy, tủ RACK-01, U18 tới U19."""
        parts = []
        if self.rack:
            parts = [self.rack.room, f"tủ {self.rack.name}", self.units_text]
        parts.append(self.place)
        return ", ".join(part for part in parts if part)

    def unit_clashes(self):
        """Thiết bị đang dùng khác nằm chồng lên chỗ này trong cùng tủ."""
        if not (self.rack_id and self.rack_unit and self.rack_height):
            return Device.objects.none()
        return (
            Device.objects.filter(
                rack=self.rack_id, is_active=True, rack_unit__lt=self.rack_unit + self.rack_height
            )
            .annotate(end=F("rack_unit") + F("rack_height"))
            .filter(end__gt=self.rack_unit)
            .exclude(pk=self.pk)
        )

    @property
    def web_url(self):
        """Địa chỉ mở nhanh. Không khai báo riêng thì dùng https cùng IP quản trị."""
        if self.mgmt_url:
            return self.mgmt_url
        if not self.mgmt_ip:
            return ""
        host = f"[{self.mgmt_ip}]" if ":" in self.mgmt_ip else self.mgmt_ip
        return f"https://{host}"

    @property
    def has_logins(self):
        """EveSystem đang giữ mật khẩu để tự kết nối tới thiết bị này."""
        monitor = getattr(self, "monitor", None)
        return self.accounts.exists() or bool(monitor and monitor.account_id)

    @property
    def icon(self):
        """Tên icon trong core/icons.py, trùng tên loại thiết bị."""
        return "server" if self.kind == self.Kind.OTHER else self.kind

    @property
    def warranty_state(self):
        if self.warranty_until is None:
            return ""
        today = timezone.localdate()
        if self.warranty_until < today:
            return "het"
        return "sap" if self.warranty_until <= today + WARRANTY_SOON else "con"


class ModuleMove(models.Model):
    """Mỗi lần gắn, tháo, chuyển một module. Chỉ thêm, không sửa."""

    module = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="moves")
    before = models.ForeignKey(
        Device, on_delete=models.PROTECT, related_name="modules_out", null=True
    )
    after = models.ForeignKey(
        Device, on_delete=models.PROTECT, related_name="modules_in", null=True
    )
    at = models.DateTimeField(auto_now_add=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    note = models.CharField("ghi chú", max_length=255, blank=True)

    class Meta:
        verbose_name = "lần gắn module"
        verbose_name_plural = "lần gắn module"
        ordering = ["-at", "-id"]

    def __str__(self):
        return self.text

    @property
    def text(self):
        if self.before and self.after:
            return f"Chuyển từ {self.before} sang {self.after}"
        return f"Gắn vào {self.after}" if self.after else f"Tháo khỏi {self.before}"


class ImportDraft(models.Model):
    """Nội dung file Excel đã đọc, chờ người dùng xem trước rồi mới nhập. Tự xoá sau một ngày."""

    class Kind(models.TextChoices):
        DEVICE = "device", "Thiết bị"
        IP = "ip", "Địa chỉ IP"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.DEVICE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    file_name = models.CharField(max_length=255)
    rows = models.JSONField()

    class Meta:
        verbose_name = "bản nháp nhập Excel"
        verbose_name_plural = "bản nháp nhập Excel"

    def __str__(self):
        return self.file_name

    @classmethod
    def start(cls, user, kind, file_name, rows):
        cls.objects.filter(user=user, kind=kind).delete()
        return cls.objects.create(user=user, kind=kind, file_name=file_name[:255], rows=rows)
