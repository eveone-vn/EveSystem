"""Giá API của từng hãng, tính USD cho một triệu token vào, ra. Hãng đổi giá thì sửa bảng này.

Tra ngày 24/12/2026. OpenAI: developers.openai.com/api/docs/pricing, mức dưới 272.000 token vào.
Claude: platform.claude.com/docs/en/about-claude/pricing, Haiku lấy mức dưới 100.000 token vào.
DeepSeek: api-docs.deepseek.com/quick_start/pricing, lấy giá giờ cao điểm, ngoài giờ rẻ bằng nửa.
EveSystem không gửi câu nào dài tới các mức trên. OpenRouter tự báo giá trong danh sách model.
"""

from decimal import Decimal

from gateway import effort
from gateway.catalog import API

BY_WAY = {
    "openai": {
        "gpt-6.2-sol": (Decimal("2"), Decimal("10")),
        "gpt-6.1-terra": (Decimal("1"), Decimal("5")),
        "gpt-6-luna": (Decimal("0.10"), Decimal("0.50")),
        "gpt-6.3-astra": (Decimal("8"), Decimal("40")),
    },
    "claude": {
        "claude-opus-5-6": (Decimal("4"), Decimal("20")),
        "claude-sonnet-5-6": (Decimal("2"), Decimal("10")),
        "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    },
    "deepseek": {
        "deepseek-flash": (Decimal("0.30"), Decimal("1.20")),
        "deepseek-v4-pro": (Decimal("1.32"), Decimal("3.96")),
    },
}
# Hãng không báo giá, quản trị viên chưa nhập: tính cao để trần tiền vẫn giữ được.
GUESS = (Decimal(10), Decimal(50))
CHECKED_ON = "24/12/2026"
MILLION = Decimal(1_000_000)
FREE, KNOWN, TYPED, GUESSED = "free", "known", "typed", "guessed"


def of(card, model):
    """(giá vào, giá ra, lấy từ đâu). Gói đăng ký, máy riêng, cổng nội bộ thì không tính tiền."""
    typed = card.price_in is not None and card.price_out is not None
    if card.kind.kind != API and not (card.kind.is_paid and (typed or not card.is_local)):
        return Decimal(0), Decimal(0), FREE
    if known := BY_WAY.get(card.way, {}).get(model):
        return *known, KNOWN
    listed = next((row[1] for row in card.listed if row[0] == model and row[1]), None)
    if listed:
        return Decimal(str(listed[0])), Decimal(str(listed[1])), KNOWN
    if typed:
        return card.price_in, card.price_out, TYPED
    return *GUESS, GUESSED


def cost(card, model, tokens_in, tokens_out):
    price_in, price_out, _ = of(card, model)
    total = (price_in * tokens_in + price_out * tokens_out) / MILLION
    return total.quantize(Decimal("0.000001"))


def most(card, model, letters, level=""):
    """Mức tốn nhiều nhất của một câu hỏi. Tính một token cho hai chữ, tiếng Việt thường ít hơn."""
    return cost(card, model, letters // 2 + 1, effort.most_tokens(level))
