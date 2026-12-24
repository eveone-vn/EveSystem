from django.contrib.postgres.operations import UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("inventory", "0002_dia_chi_trang_quan_tri")]

    operations = [UnaccentExtension()]
