from django.db.models.signals import post_save
from django.dispatch import receiver

from inventory.models import Device

from .models import Subnet
from .rules import sync_device, sync_subnet


@receiver(post_save, sender=Device, dispatch_uid="ipam:device")
def device_saved(instance, raw=False, **_):
    if not raw:
        sync_device(instance)


@receiver(post_save, sender=Subnet, dispatch_uid="ipam:subnet")
def subnet_saved(instance, raw=False, **_):
    if not raw:
        sync_subnet(instance)
