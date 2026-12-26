from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("runs", "0003_active_directory"),
    ]

    operations = [
        migrations.AlterField(
            model_name="grant",
            name="login",
            field=models.CharField(max_length=64),
        ),
    ]
