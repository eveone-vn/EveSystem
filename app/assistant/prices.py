"""Giá API của OpenAI, tính USD cho một triệu token vào, ra.

Tra ngày 24/12/2026 tại developers.openai.com/api/docs/pricing, mức dưới 272.000 token vào.
EveSystem không gửi câu nào dài tới mức đó. Hãng đổi giá thì sửa bảng này.
"""

from decimal import Decimal

from gateway.openai_key import MOST_TOKENS

PRICES = {
    "gpt-6.2-sol": (Decimal("2"), Decimal("10")),
    "gpt-6.1-terra": (Decimal("1"), Decimal("5")),
    "gpt-6-luna": (Decimal("0.10"), Decimal("0.50")),
    "gpt-6.3-astra": (Decimal("8"), Decimal("40")),
}
DEFAULT_MODEL = "gpt-6.2-sol"
CHECKED_ON = "24/12/2026"
MILLION = Decimal(1_000_000)


def cost(model, tokens_in, tokens_out):
    price_in, price_out = PRICES[model]
    total = (price_in * tokens_in + price_out * tokens_out) / MILLION
    return total.quantize(Decimal("0.000001"))


def most(model, letters):
    """Mức tốn nhiều nhất của một câu hỏi. Tính một token cho hai chữ, tiếng Việt thường ít hơn."""
    return cost(model, letters // 2 + 1, MOST_TOKENS)
