from django.apps import AppConfig


class AlertsConfig(AppConfig):
    name = "alerts"
    verbose_name = "Sự cố, cảnh báo"

    def ready(self):
        from . import receivers  # noqa: F401
