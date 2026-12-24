from django.apps import AppConfig


class DiagramConfig(AppConfig):
    name = "diagram"
    verbose_name = "Sơ đồ"

    def ready(self):
        from . import receivers  # noqa: F401
