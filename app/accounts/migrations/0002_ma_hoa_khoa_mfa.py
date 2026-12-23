from binascii import hexlify, unhexlify

import django_otp.models
from django.db import migrations

from accounts.seal import MARK, seal, unseal


def lock(apps, schema_editor):
    for device in apps.get_model("otp_totp", "TOTPDevice").objects.exclude(key__startswith=MARK):
        device.key = seal(unhexlify(device.key), device.user_id)
        device.save(update_fields=["key"])


def unlock(apps, schema_editor):
    for device in apps.get_model("otp_totp", "TOTPDevice").objects.filter(key__startswith=MARK):
        device.key = hexlify(unseal(device.key, device.user_id)).decode()
        device.save(update_fields=["key"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial"), ("otp_totp", "0003_add_timestamps")]

    operations = [
        migrations.CreateModel(
            name="AppDevice",
            fields=[],
            options={
                "verbose_name": "ứng dụng xác thực",
                "verbose_name_plural": "ứng dụng xác thực",
                "proxy": True,
                "indexes": [],
                "constraints": [],
            },
            bases=("otp_totp.totpdevice",),
            managers=[("objects", django_otp.models.DeviceManager())],
        ),
        migrations.RunPython(lock, unlock),
    ]
