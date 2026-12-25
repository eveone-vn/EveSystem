"""Mã hoá các cuộc trò chuyện đã có từ bản trước."""

from django.db import migrations

from chat.seal import in_the_open, rewrite

NAMES = ("Chat", "Turn", "Step")


def seal(apps, schema_editor):
    rewrite([apps.get_model("chat", name) for name in NAMES])


def unseal(apps, schema_editor):
    with in_the_open():
        rewrite([apps.get_model("chat", name) for name in NAMES])


class Migration(migrations.Migration):
    dependencies = [("chat", "0004_folder_trash_seal")]

    operations = [migrations.RunPython(seal, unseal)]
