"""Đưa cách kết nối đang dùng ở v0.1.6 thành thẻ MAIN. Các cột cũ giữ nguyên để quay về được."""

from django.db import migrations
from django.utils import timezone


def move(apps, schema_editor):
    settings = apps.get_model("assistant", "AiSettings").objects.filter(pk=1).first()
    if settings is None:
        return
    card_of = apps.get_model("assistant", "AiCard").objects
    key_of = apps.get_model("assistant", "AiKey").objects
    # Cách đang chọn đứng đầu, đang bật. ChatGPT, Ollama đã nối mà không chọn thì để tắt: trước
    # đây không tự chuyển cách, chỉ quản trị viên mới bật.
    connected = [settings.way]
    connected += ["chatgpt"] if settings.listed else []
    connected += ["ollama"] if settings.ollama_url else []
    for at, way in enumerate(dict.fromkeys(connected)):
        if way == "chatgpt" and not settings.listed or way == "ollama" and not settings.ollama_url:
            continue
        names = {"chatgpt": settings.listed, "ollama": settings.ollama_listed}.get(way, [])
        card = card_of.create(
            way=way,
            position=at,
            model=getattr(settings, f"{way}_model"),
            address=settings.ollama_url if way == "ollama" else "",
            listed=[[name, None] for name in names],
            # v0.1.6 chỉ lưu được key DeepSeek sau khi đánh dấu xác nhận.
            agreed_at=timezone.now() if way == "deepseek" else None,
        )
        key_of.create(card=card, slot="main", is_on=way == settings.way)


class Migration(migrations.Migration):
    dependencies = [("assistant", "0004_the_model_ai")]
    operations = [migrations.RunPython(move, migrations.RunPython.noop)]
