from datetime import timedelta

from django.core.management.base import BaseCommand

from core.loop import run_forever
from rescue.copier import Copier
from rescue.models import Place
from rescue.rclone import HEARTBEAT


class Command(BaseCommand):
    help = "Chép bản cứu hộ, backup hằng ngày ra Synology hoặc Google Drive."

    def add_arguments(self, parser):
        parser.add_argument("kind", choices=Place.Kind.values)

    def handle(self, *args, kind, **options):
        name = f"Chép ra {Place.Kind(kind).label}"
        run_forever(name, Copier(kind).tick, timedelta(seconds=3), HEARTBEAT)
