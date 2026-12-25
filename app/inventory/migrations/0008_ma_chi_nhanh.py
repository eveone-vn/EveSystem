import django.core.validators
from django.db import migrations, models

from inventory.models import CODE_HELP, code_for


def fill(apps, _):
    rows, taken = apps.get_model("inventory", "Site"), set()
    for site in rows.objects.order_by("pk"):
        site.code = code_for(site.name, taken)
        taken.add(site.code)
        site.save(update_fields=["code"])


class Migration(migrations.Migration):
    dependencies = [("inventory", "0007_loai_may_ao")]

    operations = [
        migrations.AddField(
            model_name="site",
            name="code",
            field=models.CharField(default="", max_length=6, verbose_name="mã ngắn"),
            preserve_default=False,
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="site",
            name="code",
            field=models.CharField(
                max_length=6,
                validators=[
                    django.core.validators.RegexValidator("^[A-Z0-9]{2,6}$", CODE_HELP),
                ],
                verbose_name="mã ngắn",
            ),
        ),
        migrations.AddConstraint(
            model_name="site",
            constraint=models.UniqueConstraint(models.F("code"), name="site_code_unique"),
        ),
    ]
