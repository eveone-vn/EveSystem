"""Bảng ô kiểm quyền: đọc từ form gửi lên, xếp thành dòng để mẫu vẽ."""

from .catalog import CHOICES, FULL, GROUPS, LEVELS, PARTS, RISKS

COLUMNS = ("Xem", "Sửa", "Xoá", "Toàn quyền")
NAMES = dict(LEVELS)


def read_levels(data, is_site=False):
    """{mã: mức}. Mức là ô cao nhất được tích. Riêng một chi nhánh thì bỏ phần dùng chung."""
    found = {}
    for code, part in PARTS.items():
        if is_site and part.is_shared:
            continue
        ticks = [int(value) for value in data.getlist(f"q-{code}") if value in "1234" and value]
        found[code] = min(max(ticks, default=0), part.top)
    return found


def read_risks(data):
    return {
        code: int(value) if (value := data.get(f"r-{code}", "0")) in ("0", "1", "2") else 0
        for code in RISKS
    }


def level_rows(levels, base=None, is_site=False):
    """levels: mức đang có. base: mức gốc, khác nhau thì dòng đó được đánh dấu là chỉnh riêng."""
    groups = []
    for number, (title, parts) in enumerate(GROUPS):
        rows = []
        for part in parts:
            now = min(levels.get(part.code, 0), part.top)
            is_fixed = is_site and part.is_shared
            rows.append(
                {
                    "part": part,
                    "is_own": base is not None and now != min(base.get(part.code, 0), part.top),
                    "is_fixed": is_fixed,
                    "is_view_only": part.top < FULL,
                    "ticks": [
                        {"level": level, "name": name, "on": now >= level, "has": part.top >= level}
                        for level, name in enumerate(COLUMNS, 1)
                    ],
                }
            )
        groups.append({"number": number, "title": title, "rows": rows})
    return groups


def risk_rows(risks, base=None):
    return [
        {
            "code": code,
            "name": name,
            "note": note,
            "now": risks.get(code, 0),
            "is_own": base is not None and risks.get(code, 0) != base.get(code, 0),
            "choices": CHOICES,
        }
        for code, (name, note) in RISKS.items()
    ]


def summary(levels):
    """[(mức, số chức năng, tên mức)] từ cao xuống thấp."""
    counts = {}
    for code, part in PARTS.items():
        level = min(levels.get(code, 0), part.top)
        counts[level] = counts.get(level, 0) + 1
    return [
        (level, counts[level], NAMES[level].lower())
        for level in range(4, -1, -1)
        if level in counts
    ]
