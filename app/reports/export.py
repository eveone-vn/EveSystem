"""Xuất báo cáo ra PDF cho quản lý, Excel chi tiết."""

import tempfile
from io import BytesIO

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML
from weasyprint.urls import URLFetcher

from core.xlsx import add_table, workbook
from work.views import STATES

# Bản phông đủ chữ trong một file. Phông của trang web chia làm ba phần, ghép lại trong PDF thì
# nhìn đúng nhưng chép chữ, tìm chữ bị sai.
FONTS = settings.BASE_DIR / "reports" / "fonts"
FONT_SCHEME = "phong-chu:"
OVERDUE_SHOWN = 30
INCIDENTS_SHOWN = 20


class OnlyOurFonts(URLFetcher):
    """Trình tạo PDF chỉ được đọc phông chữ có sẵn, không mở địa chỉ mạng hay file nào khác."""

    def fetch(self, url, headers=None):
        name = url.removeprefix(FONT_SCHEME)
        if url == name or name not in {path.name for path in FONTS.glob("*.ttf")}:
            raise ValueError("Báo cáo không được tải tài nguyên này")
        return super().fetch((FONTS / name).as_uri(), headers)


def file_name(report):
    place = f"-dia-diem-{report.site.pk}" if report.site else ""
    return f"bao-cao-{report.month:%Y-%m}{place}"


def pdf(report, note, author):
    html = render_to_string(
        "reports/pdf.html",
        {
            "report": report,
            "note": note,
            "author": author,
            "made_at": timezone.now(),
            "overdue_shown": report.overdue_tasks[:OVERDUE_SHOWN],
            "incidents_shown": report.incidents[:INCIDENTS_SHOWN],
        },
    )
    out = BytesIO()
    fetcher = OnlyOurFonts(allowed_protocols=["file"], allow_redirects=False)
    HTML(string=html, url_fetcher=fetcher).write_pdf(out)
    out.seek(0)
    return out


def _summary(report, note):
    yield "Báo cáo", report.title
    yield "Địa điểm", report.place
    yield "Lập ngày", report.today
    yield "Nhận xét của IT", note
    yield "Tổng số việc", report.total
    for kind in report.kinds:
        yield f"Loại: {kind['name']}", kind["count"]
    yield "Đã chốt", report.closed
    yield "Quá hạn chưa xong", report.overdue
    yield "Làm xong trễ hạn", report.closed_late
    yield "Sự cố", len(report.incidents)
    yield "Gián đoạn (phút)", round(report.outage / 60)
    if report.backup_percent is not None:
        yield "Lần backup đạt (%)", report.backup_percent


def _tasks(report):
    states = dict(STATES)
    rows = report.tasks.select_related("device", "site", "assignee").prefetch_related("notes")
    for task in rows.order_by("day", "pk"):
        yield (
            task.day,
            task.get_kind_display(),
            task.title,
            task.device and task.device.name,
            task.site and task.site.name,
            task.due_on,
            states[task.state],
            task.assignee.get_username(),
            task.minutes,
            task.result,
            "\n".join(note.text for note in task.notes.all()),
        )


def excel(report, note):
    file = tempfile.TemporaryFile()  # noqa: SIM115 (FileResponse tự đóng)
    with workbook(file) as book:
        add_table(book, "Tổng hợp", [("Mục", 28), ("Giá trị", 60)], _summary(report, note))
        task_columns = [
            ("Ngày", 12),
            ("Loại việc", 16),
            ("Nội dung", 50),
            ("Thiết bị", 22),
            ("Địa điểm", 20),
            ("Hạn", 12),
            ("Trạng thái", 12),
            ("Người làm", 14),
            ("Số phút", 9),
            ("Kết quả", 60),
            ("Ghi bổ sung", 40),
        ]
        add_table(book, "Danh sách việc", task_columns, _tasks(report))
        add_table(
            book,
            "Thiết bị sửa nhiều",
            [("Thiết bị", 26), ("Địa điểm", 22), ("Số lần sửa", 12), ("Lần gần nhất", 14)],
            (
                (row["device"].name, row["device"].site.name, row["count"], row["last"])
                for row in report.repaired
            ),
        )
        add_table(
            book,
            "Sự cố",
            [
                ("Sự cố", 50),
                ("Địa điểm", 22),
                ("Mức", 12),
                ("Bắt đầu", 20),
                ("Hết lúc", 20),
                ("Kéo dài trong tháng (phút)", 26),
            ],
            (
                (
                    row.title,
                    row.site and row.site.name,
                    row.get_level_display(),
                    row.started_at,
                    row.ended_at,
                    round(row.inside.total_seconds() / 60),
                )
                for row in report.incidents
            ),
        )
        add_table(
            book,
            "Backup",
            [("Job", 34), ("NAS", 22), ("Số lần", 9), ("Số lần đạt", 11), ("Lần đạt cuối", 20)],
            (
                (row["job"].name, row["place"], row["total"], row["good"], row["last"])
                for row in report.backups
            ),
        )
        add_table(
            book,
            "Sắp hết hạn",
            [("Mục", 40), ("Loại", 16), ("Địa điểm", 22), ("Ngày hết hạn", 14), ("Còn lại", 18)],
            (
                (
                    item.name,
                    item.kind_name,
                    item.site.name if item.site else "Toàn công ty",
                    item.day,
                    item.text,
                )
                for item in report.expiring
            ),
        )
    file.seek(0)
    return file
