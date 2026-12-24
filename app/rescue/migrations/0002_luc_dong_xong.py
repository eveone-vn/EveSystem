import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("rescue", "0001_cuu_ho_chep_ra_ngoai"),
    ]

    operations = [
        migrations.AddField(
            model_name="archive",
            name="done_at",
            field=models.DateTimeField(
                default=django.utils.timezone.now, verbose_name="đóng xong lúc"
            ),
        ),
    ]
