from django.db import migrations, models


def fill(apps, schema_editor):
    """Phiên cũ không lưu lúc vào, coi như vào ngay khi bắt đầu, giống cách tính trước đây."""
    sessions = apps.get_model("connect", "Session").objects.filter(started_at__isnull=False)
    sessions.update(entered_at=models.F("started_at"))


class Migration(migrations.Migration):
    dependencies = [("connect", "0007_trang_quan_tri")]

    operations = [
        migrations.AddField(
            model_name="session",
            name="entered_at",
            field=models.DateTimeField(null=True, verbose_name="vào thiết bị"),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop, elidable=True),
    ]
