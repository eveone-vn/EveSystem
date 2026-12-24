"""Giá API của từng hãng, tính USD cho một triệu token vào, ra. Hãng đổi giá thì sửa bảng này.

Tra ngày 24/12/2026. OpenAI: developers.openai.com/api/docs/pricing, mức dưới 272.000 token vào.
Claude: platform.claude.com/docs/en/about-claude/pricing, Haiku lấy mức dưới 100.000 token vào.
DeepSeek: api-docs.deepseek.com/quick_start/pricing, lấy giá giờ cao điểm, ngoài giờ rẻ bằng nửa.
EveSystem không gửi câu nào dài tới các mức trên.
"""

from decimal import Decimal

from gateway.net import MOST_TOKENS

OPENAI = {
    "gpt-6.2-sol": (Decimal("2"), Decimal("10")),
    "gpt-6.1-terra": (Decimal("1"), Decimal("5")),
    "gpt-6-luna": (Decimal("0.10"), Decimal("0.50")),
    "gpt-6.3-astra": (Decimal("8"), Decimal("40")),
}
CLAUDE = {
    "claude-opus-5-6": (Decimal("4"), Decimal("20")),
    "claude-sonnet-5-6": (Decimal("2"), Decimal("10")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
}
DEEPSEEK = {
    "deepseek-flash": (Decimal("0.30"), Decimal("1.20")),
    "deepseek-v4-pro": (Decimal("1.32"), Decimal("3.96")),
}
BY_WAY = {"openai": OPENAI, "claude": CLAUDE, "deepseek": DEEPSEEK}
PRICES = OPENAI | CLAUDE | DEEPSEEK
CHECKED_ON = "24/12/2026"
MILLION = Decimal(1_000_000)


def choices(models):
    """Danh sách model kèm giá, để anh thấy ngay model nào đắt."""
    return [
        (name, f"{name} ({dear} USD vào, {out} USD ra)") for name, (dear, out) in models.items()
    ]


def cost(model, tokens_in, tokens_out):
    price_in, price_out = PRICES[model]
    total = (price_in * tokens_in + price_out * tokens_out) / MILLION
    return total.quantize(Decimal("0.000001"))


def most(model, letters):
    """Mức tốn nhiều nhất của một câu hỏi. Tính một token cho hai chữ, tiếng Việt thường ít hơn."""
    return cost(model, letters // 2 + 1, MOST_TOKENS)
