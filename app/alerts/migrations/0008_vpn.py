from django.db import migrations, models

KINDS = [
    ("all", "Mất kết nối mọi địa điểm"),
    ("site", "Mất kết nối cả địa điểm"),
    ("lost", "Mất kết nối"),
    ("cpu", "CPU cao"),
    ("ram", "RAM cao"),
    ("disk", "Ổ đĩa gần đầy"),
    ("storage", "Ổ cứng, RAID"),
    ("part", "Phần cứng"),
    ("vpn", "VPN bị ngắt"),
    ("reboot", "Khởi động lại"),
    ("unread", "Không đọc được số liệu"),
    ("no-data", "Không thu được số liệu"),
    ("backup", "Backup"),
]


class Migration(migrations.Migration):
    dependencies = [("alerts", "0007_hop_canh_bao")]

    operations = [
        migrations.AlterField(
            model_name="incident",
            name="kind",
            field=models.CharField(choices=KINDS, max_length=20, verbose_name="loại"),
        ),
    ]
