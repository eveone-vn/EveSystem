from django.apps import AppConfig


class BrainConfig(AppConfig):
    name = "brain"
    verbose_name = "Second Brain"

    def ready(self):
        from . import index

        index.watch()
