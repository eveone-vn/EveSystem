import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited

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


@audited()
class Site(models.Model):
    name = models.CharField("tên địa điểm", max_length=100)
    address = models.CharField("địa chỉ", max_length=255, blank=True)
    note = models.TextField("ghi chú", max_length=2000, blank=True)

    class Meta:
        verbose_name = "địa điểm"
        verbose_name_plural = "địa điểm"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="site_name_unique")]

    def __str__(self):
        return self.name


class DeviceQuerySet(models.QuerySet):
    def search(self, text):
        """Mỗi từ phải có ở ít nhất một trường, vì vậy gõ "forti truso" vẫn tìm ra."""
        found = self
        for word in text.split()[:8]:
            match = models.Q()
            for field in ("name", "vendor", "model", "serial", "mgmt_ip", "site__name", "place"):
                match |= models.Q(**{f"{field}__icontains": word})
            found = found.filter(match)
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
        STORAGE = "storage", "Lưu trữ"
        UPS = "ups", "Bộ lưu điện"
        CAMERA = "camera", "Camera"
        PRINTER = "printer", "Máy in"
        OTHER = "other", "Khác"

    name = models.CharField("tên thiết bị", max_length=100)
    kind = models.CharField("loại", max_length=20, choices=Kind.choices)
    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.PROTECT, related_name="devices"
    )
    place = models.CharField("vị trí đặt", max_length=150, blank=True)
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
        constraints = [models.UniqueConstraint(Lower("name"), name="device_name_unique")]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("thiet-bi-chi-tiet", args=[self.pk])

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
    def warranty_state(self):
        if self.warranty_until is None:
            return ""
        today = timezone.localdate()
        if self.warranty_until < today:
            return "het"
        return "sap" if self.warranty_until <= today + WARRANTY_SOON else "con"


class ImportDraft(models.Model):
    """Nội dung file Excel đã đọc, chờ người dùng xem trước rồi mới nhập. Tự xoá sau một ngày."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    file_name = models.CharField(max_length=255)
    rows = models.JSONField()

    class Meta:
        verbose_name = "bản nháp nhập Excel"
        verbose_name_plural = "bản nháp nhập Excel"

    def __str__(self):
        return self.file_name
