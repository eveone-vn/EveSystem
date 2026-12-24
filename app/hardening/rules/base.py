from collections.abc import Callable
from dataclasses import dataclass

from security.models import Level


@dataclass(frozen=True)
class Rule:
    """Một điều cần kiểm tra trên một loại thiết bị.

    check(cấu hình) trả về các chỗ chưa đạt: số dòng trong file cấu hình, hoặc một câu mô tả khi
    lỗi là do thiếu dòng. Danh sách rỗng là đạt. code không được đổi vì đi vào khoá của phát hiện.
    """

    code: str
    level: Level
    title: str
    why: str
    fix: str
    link: str
    # Không có với câu hỏi người dùng tự trả lời.
    check: Callable | None = None


class NotUsed(Exception):
    """Thiết bị không dùng tính năng này nên không cần xét."""


class Unknown(Exception):
    """File cấu hình không đủ để kết luận, nội dung là lý do. Không tạo phát hiện."""


def unless(found, problem):
    """Thiếu thì trả về câu mô tả."""
    return [] if found else [problem]
