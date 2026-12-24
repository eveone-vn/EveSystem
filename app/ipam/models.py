import ipaddress

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.contrib.postgres.indexes import OpClass
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F
from django.utils import timezone

from audit.tracking import audited
from core.find import has, words
from inventory.models import Device, Site

from .fields import NetworkField

# Dải IPv6 có quá nhiều địa chỉ để đếm, để vẽ.
MAX_COUNTED = 2**16


@audited()
class Vlan(models.Model):
    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.PROTECT, related_name="vlans"
    )
    number = models.PositiveSmallIntegerField(
        "số VLAN", validators=[MinValueValidator(1), MaxValueValidator(4094)]
    )
    name = models.CharField("tên VLAN", max_length=100, blank=True)

    class Meta:
        verbose_name = "VLAN"
        verbose_name_plural = "VLAN"
        ordering = ["site__name", "number"]
        constraints = [
            models.UniqueConstraint(fields=["site", "number"], name="vlan_number_unique"),
            models.CheckConstraint(
                name="vlan_number_range", condition=models.Q(number__range=(1, 4094))
            ),
        ]

    def __str__(self):
        return f"VLAN {self.number}, {self.name}" if self.name else f"VLAN {self.number}"


@audited()
class Subnet(models.Model):
    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.PROTECT, related_name="subnets"
    )
    network = NetworkField("dải IP")
    name = models.CharField("dùng cho", max_length=100, blank=True)
    vlan = models.ForeignKey(
        Vlan,
        verbose_name="VLAN",
        on_delete=models.PROTECT,
        related_name="subnets",
        null=True,
        blank=True,
    )
    gateway = models.GenericIPAddressField("gateway", null=True, blank=True)
    dhcp_from = models.GenericIPAddressField("DHCP từ", null=True, blank=True)
    dhcp_to = models.GenericIPAddressField("DHCP tới", null=True, blank=True)
    note = models.TextField("ghi chú", max_length=2000, blank=True)

    class Meta:
        verbose_name = "dải IP"
        verbose_name_plural = "dải IP"
        ordering = ["site__name", "vlan__number", "network"]
        constraints = [
            # Hai địa điểm được dùng chung một dải, trong cùng địa điểm thì không chồng lên nhau.
            ExclusionConstraint(
                name="subnet_overlap",
                expressions=[
                    ("site", RangeOperators.EQUAL),
                    (OpClass(F("network"), name="inet_ops"), RangeOperators.OVERLAPS),
                ],
            ),
        ]

    def __str__(self):
        return str(self.network)

    def save(self, *args, **kwargs):
        self.network = self._meta.get_field("network").to_python(self.network)
        super().save(*args, **kwargs)

    def validate_constraints(self, exclude=None):
        # Biểu mẫu tự kiểm tra để nêu được tên dải bị chồng.
        super().validate_constraints(exclude={*(exclude or ()), "network"})

    @property
    def title(self):
        return self.name or (str(self.vlan) if self.vlan else str(self.network))

    @property
    def size(self):
        """Số địa chỉ gán được cho máy, không tính địa chỉ mạng, địa chỉ broadcast."""
        total = self.network.num_addresses
        return total if self.network.version == 6 or total <= 2 else total - 2

    @property
    def countable(self):
        return self.size <= MAX_COUNTED

    def usable(self, address):
        address = ipaddress.ip_address(address)
        if address not in self.network:
            return False
        if self.network.version == 6 or self.network.num_addresses <= 2:
            return True
        return address not in (self.network.network_address, self.network.broadcast_address)

    def in_dhcp(self, address):
        if not (self.dhcp_from and self.dhcp_to):
            return False
        first, last = map(ipaddress.ip_address, (self.dhcp_from, self.dhcp_to))
        return first <= ipaddress.ip_address(address) <= last

    @property
    def dhcp_size(self):
        if not (self.dhcp_from and self.dhcp_to):
            return 0
        first, last = map(ipaddress.ip_address, (self.dhcp_from, self.dhcp_to))
        return int(last) - int(first) + 1


class IpAddressQuerySet(models.QuerySet):
    def search(self, text):
        found = self
        fields = ("name", "device__name", "subnet__name", "subnet__vlan__name", "note")
        for word in words(text):
            found = found.filter(has(fields, word) | models.Q(address__icontains=word))
        return found


@audited()
class IpAddress(models.Model):
    class State(models.TextChoices):
        USED = "used", "Đang dùng"
        RESERVED = "reserved", "Giữ chỗ"

    subnet = models.ForeignKey(
        Subnet, verbose_name="dải IP", on_delete=models.PROTECT, related_name="addresses"
    )
    address = models.GenericIPAddressField("địa chỉ IP")
    state = models.CharField("trạng thái", max_length=10, choices=State.choices, default=State.USED)
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị",
        on_delete=models.CASCADE,
        related_name="addresses",
        null=True,
        blank=True,
    )
    name = models.CharField("dùng cho", max_length=150, blank=True)
    note = models.CharField("ghi chú", max_length=255, blank=True)
    # Dòng này đi theo ô IP quản trị của thiết bị, đổi ở trang thiết bị.
    is_mgmt = models.BooleanField("IP quản trị", default=False)
    created_at = models.DateTimeField("ngày ghi", auto_now_add=True)

    objects = IpAddressQuerySet.as_manager()

    class Meta:
        verbose_name = "địa chỉ IP"
        verbose_name_plural = "địa chỉ IP"
        ordering = ["address"]
        constraints = [
            models.UniqueConstraint(fields=["subnet", "address"], name="ip_unique_in_subnet"),
        ]

    def __str__(self):
        return self.address

    @property
    def owner(self):
        return self.device.name if self.device else self.name


class ArpSeen(models.Model):
    """IP đang có máy dùng thật, đọc từ bảng ARP của tường lửa, router. Chỉ để đưa khuyến nghị."""

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="arp")
    address = models.GenericIPAddressField("địa chỉ IP")
    mac = models.CharField("địa chỉ MAC", max_length=17)
    old_mac = models.CharField("MAC trước đó", max_length=17, blank=True)
    # Rỗng là chưa đổi lần nào, hoặc đã có người kiểm tra lần đổi đó.
    mac_changed_at = models.DateTimeField("đổi MAC lúc", null=True)
    source = models.ForeignKey(
        Device, verbose_name="đọc từ", on_delete=models.CASCADE, related_name="+"
    )
    first_seen = models.DateTimeField("thấy lần đầu", default=timezone.now)
    last_seen = models.DateTimeField("thấy lần cuối", default=timezone.now)
    is_ignored = models.BooleanField("đã bỏ qua", default=False)

    class Meta:
        verbose_name = "IP thấy trong bảng ARP"
        verbose_name_plural = "IP thấy trong bảng ARP"
        ordering = ["address"]
        constraints = [
            models.UniqueConstraint(fields=["site", "address"], name="arp_unique_in_site")
        ]

    def __str__(self):
        return self.address
