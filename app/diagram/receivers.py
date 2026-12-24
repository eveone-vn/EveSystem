from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from inventory.models import Device

from .models import Link, ServerRole


@receiver(pre_save, sender=Device, dispatch_uid="diagram:before")
def device_before(instance, raw=False, **_):
    instance._diagram_before = None
    if not raw and instance.pk:
        before = Device.objects.filter(pk=instance.pk).values("site_id", "is_active", "parent_id")
        instance._diagram_before = before.first()


@receiver(post_save, sender=Device, dispatch_uid="diagram:after")
def device_after(instance, raw=False, **_):
    """Thiết bị đổi chỗ hoặc dùng lại thì dây cũ chưa chắc còn đúng."""
    before = getattr(instance, "_diagram_before", None)
    if raw or not before:
        return
    moved = before["site_id"] != instance.site_id
    back = instance.is_active and not before["is_active"]
    if moved or back:
        for link in Link.objects.of_device(instance).filter(needs_check=False):
            # VPN nối hai địa điểm, thiết bị chuyển nơi khác cũng phải xem lại như dây mạng.
            link.needs_check = True
            link.save(update_fields=["needs_check"])
    if moved:
        # Máy ảo đi theo máy chủ của nó, máy ảo đổi địa điểm một mình thì bỏ máy chủ cũ.
        for role in ServerRole.objects.filter(device=instance).exclude(host=None):
            if role.host.site_id != instance.site_id:
                role.host = None
                role.save()
        for role in ServerRole.objects.filter(host=instance).select_related("device"):
            role.device.site = instance.site
            role.device.save()
