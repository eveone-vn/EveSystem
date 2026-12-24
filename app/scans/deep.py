"""Đổi kết quả của Greenbone thành phát hiện. Phần giải thích giữ nguyên tiếng Anh của hãng."""

from collections import defaultdict
from urllib.parse import urlsplit

from security.findings import Seen
from security.models import Level

# Phân biệt với khoá của quét thường, ví dụ scan:d5:nvt:1.3.6.1.4.1.25623.1.0.10330.
MARK = ":nvt:"
MOST_EVIDENCE = 4000
MOST_LINK = 300
# Lỗi mà quét thường cũng tìm ra, có giải thích tiếng Việt. Đã có mục đó thì không ghi thêm.
_NVT = "1.3.6.1.4.1.25623.1.0."
SAME = {
    f"{_NVT}{number}": codes
    for number, codes in {
        900600: ("ftp-anon",),
        108528: ("ftp", "ftp-anon"),
        108522: ("telnet",),
        801993: ("ssh1",),
        105611: ("ssh-broken", "ssh-old"),
        105610: ("ssh-broken", "ssh-old"),
        150713: ("ssh-broken", "ssh-old"),
        111012: ("ssl",),
        117274: ("tls",),
        103955: ("cert-over",),
        104831: ("docker",),
        140162: ("smart-install",),
        100080: ("rsh",),
        100111: ("rsh",),
    }.items()
}


def level_of(severity):
    """Theo thang CVSS."""
    if severity >= 9:
        return Level.CRITICAL
    if severity >= 7:
        return Level.HIGH
    return Level.MEDIUM if severity >= 4 else Level.LOW


def _link(row):
    if row["cves"]:
        return f"https://nvd.nist.gov/vuln/detail/{row['cves'][0]}"
    for link in row["links"]:
        try:
            parts = urlsplit(link)
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and parts.netloc and len(link) <= MOST_LINK:
            return link
    return ""


def read(host, prefix, results, known=()):
    """Một lỗi trên nhiều cổng của cùng một máy là một phát hiện.

    known: mã các lỗi quét thường đang ghi cho máy này.
    """
    groups = defaultdict(list)
    for row in results:
        if not set(SAME.get(row["oid"], ())) & set(known):
            groups[row["oid"]].append(row)
    found = []
    for oid, rows in groups.items():
        worst = max(rows, key=lambda row: row["severity"])
        ports = sorted({row["port"] for row in rows})
        proof = "\n\n".join(f"Cổng {row['port']}\n{row['evidence']}".strip() for row in rows)
        facts = f"CVSS {worst['severity']:.1f}"
        if worst["cves"]:
            facts += f", {', '.join(worst['cves'])}"
        why = [facts, worst["summary"], worst["insight"]]
        found.append(
            Seen(
                key=f"{prefix.removesuffix(':')}{MARK}{oid}",
                level=level_of(worst["severity"]),
                title=worst["name"],
                device_id=host.device_id,
                place=host.ip,
                why="\n\n".join(part for part in why if part),
                evidence=f"IP {host.ip}\n{proof}"[:MOST_EVIDENCE],
                fix=worst["solution"] or "Greenbone chưa có cách sửa cho lỗi này.",
                link=_link(worst),
                mark=", ".join(ports)[:200],
            )
        )
    return found
