from django.apps import AppConfig


class IpamConfig(AppConfig):
    name = "ipam"
    verbose_name = "IP, VLAN"

    def ready(self):
        from . import receivers  # noqa: F401
