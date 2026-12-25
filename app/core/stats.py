"""Hàng ô tóm tắt ở đầu trang, cùng kiểu với ô ở Tổng quan."""


def stat(icon, title, value, text, level="", url="", unit=""):
    return {
        "icon": icon,
        "title": title,
        "value": value,
        "unit": unit,
        "text": text,
        "level": level,
        "url": url,
    }
