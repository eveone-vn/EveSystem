from django.db import migrations


def fill(apps, schema_editor):
    Device = apps.get_model("inventory", "Device")
    for pk in Device.objects.filter(asset_code="").values_list("pk", flat=True):
        Device.objects.filter(pk=pk).update(asset_code=f"TB-{pk:04d}")


class Migration(migrations.Migration):
    dependencies = [("inventory", "0004_vi_tri_module")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
