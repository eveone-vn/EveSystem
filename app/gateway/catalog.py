"""Mười ba thẻ của trang Kết nối Model AI: hãng nào, kết nối ra sao, có model gì.

Danh sách, thứ tự lấy theo EveBrain (server/eve/providers/catalog.py, MIT). Mã "claude" là thẻ
Anthropic API, giữ tên cũ để số liệu từ bản trước vẫn đọc được. Cổng AI cùng trang web dùng chung.
"""

import re
from dataclasses import dataclass

PLAN, API, LOCAL, BRIDGE = "plan", "api", "local", "gateway"
KIND_NAMES = {
    PLAN: "Gói đăng ký",
    API: "API key",
    LOCAL: "Máy riêng",
    BRIDGE: "Cổng tương thích",
}
# Không đoán được khuôn key của mọi hãng nên chỉ chặn chữ lạ. Chữ đầu riêng ghi ở start.
KEY = re.compile(r"[A-Za-z0-9._~+/=:-]{8,400}")


@dataclass(frozen=True)
class Card:
    id: str
    label: str
    kind: str
    # Số token đọc được trong một lần hỏi, để vẽ vòng dung lượng dưới ô nhập.
    window: int
    default: str = ""
    # Danh sách dùng khi chưa hỏi được hãng.
    models: tuple = ()
    has_effort: bool = True
    # Nhập được nhiều key, nhiều tài khoản.
    is_multi: bool = True
    # Key bỏ trống được.
    key_optional: bool = False
    # Phải đánh dấu Tôi đã hiểu trước khi lưu key.
    notice: str = ""
    start: str = ""
    guide: tuple = ()

    @property
    def kind_name(self):
        return KIND_NAMES[self.kind]

    @property
    def has_address(self):
        return self.kind in (LOCAL, BRIDGE)

    @property
    def is_paid(self):
        """Tính tiền theo lượng dùng. Cổng tương thích thì tuỳ địa chỉ, xem prices.py."""
        return self.kind in (API, BRIDGE)


CARDS = (
    Card(
        "claude_code", "Claude Code", PLAN, 1_000_000, "claude-opus-5-6",
        ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"),
    ),
    Card("chatgpt", "ChatGPT", PLAN, 272_000),
    Card(
        "claude", "Anthropic API", API, 1_000_000, "claude-opus-5-6",
        ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"), start="sk-ant-",
    ),
    Card(
        "openai", "OpenAI", API, 272_000, "gpt-6.2-sol",
        ("gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra"), start="sk-",
    ),
    Card("openrouter", "OpenRouter", API, 128_000, "openrouter/auto", start="sk-or-"),
    Card("gemini", "Google Gemini", API, 1_000_000, "gemini-2.5-flash"),
    Card(
        "groq", "Groq", API, 131_072, "openai/gpt-oss-120b",
        ("openai/gpt-oss-20b", "qwen/qwen3-32b", "openai/gpt-oss-120b"), start="gsk_",
    ),
    Card(
        "deepseek", "DeepSeek", API, 128_000, "deepseek-flash",
        ("deepseek-flash", "deepseek-v4-pro"), start="sk-",
        notice="Máy chủ API của DeepSeek đặt tại Trung Quốc. Nội dung gửi qua thẻ này đã che, "
        "nhưng vẫn được xử lý, lưu ở đó theo luật Trung Quốc. Không dùng thẻ này cho dữ liệu "
        "công ty nhạy cảm.",
    ),
    Card(
        "ollama_cloud", "Ollama Cloud", API, 128_000, has_effort=False,
        guide=(
            "Vào ollama.com, đăng nhập rồi mở Settings > API Keys để tạo một key mới.",
            "Dán key vào ô bên dưới rồi bấm Kiểm tra và lưu. EveSystem tự đọc danh sách model.",
            "Tên model có đuôi, ví dụ gpt-oss:120b-cloud: giữ nguyên đuôi khi chọn.",
        ),
    ),
    Card(
        "muse", "Muse", API, 128_000, "muse-spark-1.3", ("muse-spark-1.3",), has_effort=False,
        guide=(
            "Vào dev.meta.ai, đăng nhập rồi tạo API key. Meta tính phí theo lượng dùng.",
            "Dán key vào ô bên dưới rồi bấm Kiểm tra và lưu. EveSystem tự đọc danh sách model.",
        ),
    ),
    Card("ollama", "Ollama (Local)", LOCAL, 16_384, is_multi=False, key_optional=True),
    Card(
        "openai_compat", "OpenAI Compatible", BRIDGE, 128_000,
        has_effort=False, is_multi=False, key_optional=True,
    ),
    Card(
        "anthropic_compat", "Anthropic Compatible", BRIDGE, 200_000,
        has_effort=False, is_multi=False,
    ),
)  # fmt: skip
BY_ID = {card.id: card for card in CARDS}
# Thứ tự các ô ở mục Kết nối thêm nhà cung cấp, theo EveBrain.
TILES = (
    "claude_code", "chatgpt", "gemini", "deepseek", "claude", "openai", "openrouter", "groq",
    "ollama_cloud", "muse", "anthropic_compat", "openai_compat",
)  # fmt: skip


def _parts(name):
    """gemini-3.5-flash: ({gemini, flash}, (3.5,))"""
    words, version = set(), []
    for piece in re.split(r"[-_:/@ ]+", name.lower()):
        if re.fullmatch(r"\d+(\.\d+)?", piece):
            version.append(float(piece))
        elif piece:
            words.add(piece)
    return words, version


def nearest(default, names):
    """Các model cùng họ với model mặc định, gần nhất trước. Hãng hay bỏ tên cũ mà không báo."""
    words, _ = _parts(default)
    ranked = []
    for at, name in enumerate(names):
        mine, version = _parts(name)
        if name == default or not words or not words <= mine:
            continue
        more = mine - words
        rank = 0 if more == {"latest"} else 1 + len(more)
        ranked.append((rank, [-number for number in version], at, name))
    return [row[-1] for row in sorted(ranked)]


def default_of(card, names):
    """Model dùng khi quản trị viên chưa chọn: tên có sẵn, cùng họ, rồi tới tên đầu danh sách."""
    if card.default and (card.default in names or not names):
        return card.default
    return next(iter([*nearest(card.default, names), *names]), "")
