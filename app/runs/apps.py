from django.apps import AppConfig


class RunsConfig(AppConfig):
    name = "runs"
    verbose_name = "chạy lệnh"

    def ready(self):
        from . import signals  # noqa: F401
