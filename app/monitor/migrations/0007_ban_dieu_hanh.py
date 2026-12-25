from django.db import migrations
from django.db.models import F


# Chép lại bố cục lúc phát hành. Mẫu trong dashboards.py đổi về sau thì bước này vẫn chạy như cũ.
PAGES = (
    (
        "Bàn điều hành",
        (
            ("queue", 0, 0, 7, 5),
            ("path", 7, 0, 5, 5),
            ("gateway", 0, 5, 7, 5),
            ("day", 7, 5, 5, 5),
            ("load", 0, 10, 4, 4),
            ("disks", 4, 10, 4, 4),
            ("hardware", 8, 10, 4, 4),
            ("week", 0, 14, 5, 4),
            ("changes", 5, 14, 4, 4),
            ("todo", 9, 14, 3, 4),
            ("logs", 0, 18, 4, 4),
            ("security", 4, 18, 4, 4),
            ("expiry", 8, 18, 4, 4),
        ),
    ),
    (
        "Theo sơ đồ",
        (
            ("path", 0, 0, 8, 6),
            ("queue", 8, 0, 4, 6),
            ("gateway", 0, 6, 8, 5),
            ("day", 8, 6, 4, 5),
        ),
    ),
)


def widgets_of(rows):
    return [
        {"id": number, "kind": kind, "x": x, "y": y, "w": w, "h": h}
        for number, (kind, x, y, w, h) in enumerate(rows, 1)
    ]


def add(apps, schema_editor):
    """Tài khoản đã có trang riêng: thêm hai trang mới lên đầu, trang cũ giữ nguyên bố cục."""
    page = apps.get_model("monitor", "Dashboard")
    for owner in page.objects.order_by().values_list("owner_id", flat=True).distinct():
        mine = page.objects.filter(owner_id=owner)
        names = {name.lower() for name in mine.values_list("name", flat=True)}
        fresh = [row for row in PAGES if row[0].lower() not in names]
        mine.update(position=F("position") + len(fresh))
        page.objects.bulk_create(
            page(owner_id=owner, name=name, position=index, widgets=widgets_of(rows))
            for index, (name, rows) in enumerate(fresh)
        )


class Migration(migrations.Migration):
    dependencies = [("monitor", "0006_mat_khau_vao_kho")]

    # Quay lại bản cũ thì hai trang mới dùng khối bản cũ không có, nên bỏ đi.
    operations = [
        migrations.RunPython(
            add,
            lambda apps, _: apps.get_model("monitor", "Dashboard")
            .objects.filter(name__in=[name for name, _ in PAGES])
            .delete(),
        )
    ]
