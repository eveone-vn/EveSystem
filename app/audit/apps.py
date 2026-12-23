from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "audit"
    verbose_name = "Nhật ký kiểm toán"

    def ready(self):
        from . import receivers  # noqa: F401
