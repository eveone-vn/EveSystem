"""Model, mức suy nghĩ chọn riêng cho một cuộc trò chuyện."""

from assistant.models import AiCard
from gateway import effort
from gateway.catalog import BY_ID

SPLIT = "|"


def is_connected(way):
    return any(card.way == way for card in AiCard.connected())


def _names(card):
    """Tên model của thẻ, model đang dùng đứng trước."""
    names = card.model_names
    used = card.used_model
    return [used, *(name for name in names if name != used)] if used else names


def options(chat=None):
    """Thứ hiện trong khung chọn model: từng thẻ đang kết nối kèm model của thẻ."""
    way, model = (chat.way, chat.model) if chat else ("", "")
    found = []
    for at, card in enumerate(AiCard.connected()):
        rows = [
            {
                "value": f"{card.way}{SPLIT}{name}",
                "name": name,
                "is_picked": card.way == way and name == (model or card.used_model),
            }
            for name in _names(card)
        ]
        # Gói ChatGPT, Ollama chưa đọc được danh sách thì vẫn chọn được cả thẻ.
        rows = rows or [{"value": f"{card.way}{SPLIT}", "name": "Mặc định", "is_picked": False}]
        found.append({"card": card, "models": rows, "is_main": at == 0})
    return found


def current(chat, setup):
    """Thẻ sẽ trả lời câu tiếp theo, tên model hiện trên nút."""
    way = chat.way if chat else ""
    card = next((c for c in AiCard.connected() if c.way == way), None) if way else setup.main
    if card is None:
        return {"card": None, "name": BY_ID[way].label if way else "Chưa kết nối Model"}
    name = (chat.model if way else "") or card.used_model or card.label
    return {"card": card, "name": name, "is_own": bool(way), "window": card.kind.window}


def read(post):
    """(thẻ, model, mức) từ biểu mẫu. None khi trang gửi lên không có phần chọn model."""
    if "chon" not in post:
        return None
    level = post.get("muc", "")
    level = level if level in effort.LEVELS else ""
    way, _, model = post["chon"].partition(SPLIT)
    card = next((c for c in AiCard.connected() if c.way == way), None)
    if card is None:
        return "", "", level
    return way, model if model in card.model_names else "", level


def ring(chat, turns, now):
    """Phần ngữ cảnh đã dùng, theo câu trả lời gần nhất có số token."""
    used = next((turn.context for turn in reversed(turns) if turn.context), 0) if chat else 0
    window = now.get("window", 0)
    if not used or not window:
        return None
    share = min(100, max(1, round(100 * used / window)))
    level = "high" if share >= 90 else "mid" if share >= 70 else "low"
    return {"used": used, "window": window, "share": share, "level": level}
