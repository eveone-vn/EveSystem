"""Gửi báo cáo tháng qua email.

Chỉ gửi khi người dùng bấm, mỗi lần bấm thử đúng một lần. Lỗi thì báo ngay trên trang để
bấm lại, không tự gửi sau đó vì người nhận là quản lý.
"""

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from audit.log import record
from audit.models import AuditEvent
from delivery import senders
from delivery.models import DeliverySettings
from delivery.senders import SendError
from monitor.templatetags.so_lieu import khoang

from . import export
from .figures import month_name
from .models import ReportMail

# Người bấm đã rời trang từ lâu thì không gửi nữa.
STALE = timedelta(minutes=2)
REMIND_DAYS = 10
TOO_LATE = "Bộ gửi tin không chạy nên email chưa đi. Bấm gửi lại"
UNSURE = "Đang gửi thì bị ngắt. Xem mục Đã gửi trong hộp thư Gmail trước khi gửi lại"
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def due_report(today):
    """Ngày đầu của tháng trước nếu chưa gửi báo cáo tháng đó. Chỉ nhắc trong 10 ngày đầu tháng."""
    month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    is_sent = ReportMail.objects.sent().filter(month=month).exists()
    return None if is_sent or today.day > REMIND_DAYS else month


def default_subject(report):
    place = f", {report.site.name}" if report.site else ""
    return f"Báo cáo IT {month_name(report.month)}{place}"[:200]


def body(report, note):
    lines = [f"{report.title}, {report.place}", ""]
    if note:
        lines += [note, ""]
    lines += [
        "Số liệu chính",
        f"- Công việc: {report.total}, đã chốt {report.closed}, quá hạn {report.overdue}",
        f"- Sự cố: {len(report.incidents)}, gián đoạn {khoang(report.outage)}",
    ]
    if report.backup_percent is not None:
        lines.append(f"- Lần backup đạt: {report.backup_percent}%")
    lines += ["", "Chi tiết nằm trong file PDF, Excel đính kèm."]
    return "\n".join(lines)


def _give_up():
    """Kết thúc những lần gửi không ai lấy đi, để còn gửi lại được."""
    for row in ReportMail.objects.filter(
        done_at=None, created_at__lt=timezone.now() - STALE
    ).select_for_update(skip_locked=True):
        _finish(row, UNSURE if row.is_taken else TOO_LATE)


def ask(report, note, user, to, subject):
    """Xếp một email. Trả về None khi cùng báo cáo đó đang chờ gửi."""
    row = ReportMail(
        month=report.month,
        site=report.site,
        user=user,
        to=to,
        subject=subject,
        text=body(report, note),
        name=export.file_name(report),
        pdf=export.pdf(report, note, user.get_username()).read(),
        excel=export.excel(report, note).read(),
    )
    try:
        with transaction.atomic():
            _give_up()
            row.save()
            record(AuditEvent.Action.EXPORT, f"Bấm gửi email {report.title} tới {to}")
    except IntegrityError:
        return None
    return row


def _finish(row, error=""):
    row.finish(error)
    state = f"không được: {error}" if error else "xong"
    record(
        AuditEvent.Action.EXPORT, f"Gửi email báo cáo {row} {state}, tới {row.to}", actor=row.user
    )


def send_waiting():
    """Container gui-tin gọi mỗi lượt."""
    with transaction.atomic():
        _give_up()
        # Còn lại is_taken là đang gửi dở thì container khởi động lại.
        for row in ReportMail.objects.filter(done_at=None, is_taken=True):
            _finish(row, UNSURE)
    for row in ReportMail.objects.filter(done_at=None).select_related("site", "user"):
        ReportMail.objects.filter(pk=row.pk).update(is_taken=True)
        files = [
            (f"{row.name}.pdf", bytes(row.pdf), "application/pdf"),
            (f"{row.name}.xlsx", bytes(row.excel), EXCEL),
        ]
        try:
            setup = DeliverySettings.load()
            if not setup.can_mail:
                raise SendError("Chưa khai báo hộp thư Gmail dùng để gửi")
            senders.send_mail(setup, row.subject, row.text, files, to=row.to)
        except SendError as problem:
            _finish(row, str(problem))
        else:
            _finish(row)
