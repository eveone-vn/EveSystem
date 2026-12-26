from django.db import migrations
from django.utils import timezone

from access.catalog import ROLES


def fill(apps, _):
    """Vai trò có sẵn. Tài khoản thường tạo từ trước chỉ còn quyền xem, chờ Super Admin gán lại."""
    rows = {}
    for number, (code, name, note, levels, risks) in enumerate(ROLES, 1):
        rows[code] = apps.get_model("access", "Role").objects.create(
            code=code, name=name, note=note, levels=levels, risks=risks, position=number
        )
    viewers = apps.get_model("wall", "Viewer").objects.values("user_id")
    people = apps.get_model("accounts", "User").objects.filter(is_superuser=False)
    for user in people.exclude(pk__in=viewers):
        apps.get_model("access", "Member").objects.create(
            user=user, role=rows["thuc-tap"], is_everywhere=True, activated_at=timezone.now()
        )


class Migration(migrations.Migration):
    dependencies = [("access", "0001_ban_dau"), ("wall", "0001_initial")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
