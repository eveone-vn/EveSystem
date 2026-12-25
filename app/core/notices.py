"""Danh sách thành phần của bên thứ ba, mở ngay trong ứng dụng.

core/ma-nguon-mo.md là bản chép của THIRD-PARTY-NOTICES.md ở gốc repo, vì image chỉ có thư mục app.
Hai file phải giống nhau, core/tests/test_settings.py kiểm tra.
"""

from functools import cache
from pathlib import Path

FILE = Path(__file__).with_name("ma-nguon-mo.md")


@cache
def page():
    from brain.markdown import render

    # Bỏ tiêu đề đầu vì trang đã có. LICENSE nằm ở gốc repo, trong ứng dụng không có địa chỉ.
    text = FILE.read_text(encoding="utf-8").partition("\n")[2]
    return render(text.replace("[LICENSE](LICENSE)", "LICENSE"), {})
