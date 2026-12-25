import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

FIELD = {
    "on_delete": django.db.models.deletion.PROTECT,
    "related_name": "+",
    "to": settings.AUTH_USER_MODEL,
    "verbose_name": "giao cho",
}


class Migration(migrations.Migration):
    """Trước v0.1.8 người lập kế hoạch cũng là người làm."""

    dependencies = [
        ("plans", "0002_mau_co_san"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AlterField(
            model_name="plan",
            name="owner",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
                verbose_name="người lập",
            ),
        ),
        migrations.AddField("plan", "assignee", models.ForeignKey(null=True, **FIELD)),
        # Kiểm tra khoá ngoại ngay, để bước sau đổi được cột trong cùng giao dịch.
        migrations.RunSQL(
            "UPDATE plans_plan SET assignee_id = owner_id; SET CONSTRAINTS ALL IMMEDIATE",
            migrations.RunSQL.noop,
        ),
        migrations.AlterField("plan", "assignee", models.ForeignKey(**FIELD)),
    ]
