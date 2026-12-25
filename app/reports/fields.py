"""Các ô dùng được trong file mẫu: tên ô, nghĩa của nó, cách lấy số liệu."""

from django.utils import timezone

from monitor.templatetags.so_lieu import khoang

from . import fill, package, samples
from .models import ReportTemplate

Kind = ReportTemplate.Kind
UNKNOWN = "Chưa ghi"

_INCIDENT = [
    ("ten", "Tên sự cố"),
    ("dia_diem", "Địa điểm"),
    ("muc", "Mức: Cảnh báo, Khẩn cấp"),
    ("bat_dau", "Lúc bắt đầu"),
    ("het_luc", "Lúc hết"),
    ("keo_dai", "Kéo dài bao lâu"),
]
_BRIEF = [
    ("dien_bien", "Diễn biến"),
    ("anh_huong", "Ảnh hưởng"),
    ("nguyen_nhan", "Nguyên nhân"),
    ("xu_ly", "Đã xử lý"),
    ("phong_ngua", "Phòng ngừa"),
]
_MADE = [("nguoi_lap", "Người xuất file"), ("ngay_lap", "Ngày xuất file")]
_NUMBER = ("stt", "Số thứ tự")
# Loại báo cáo: ([ô thường], [(nhóm, tên nhóm, [ô trong hàng lặp])])
FIELDS = {
    Kind.BRIEF: (
        [
            *_INCIDENT,
            ("thiet_bi", "Thiết bị"),
            ("loai", "Loại sự cố"),
            ("nguoi_nhan", "Người nhận xử lý"),
            ("nhan_luc", "Lúc nhận xử lý"),
            *_BRIEF,
            ("nguoi_viet", "Người viết tóm tắt"),
            *_MADE,
        ],
        [],
    ),
    Kind.MONTHLY: (
        [
            ("thang", "Tháng báo cáo, dạng 11/2026"),
            ("dia_diem", "Địa điểm đang chọn"),
            *_MADE,
            ("nhan_xet", "Nhận xét của IT"),
            ("tong_viec", "Tổng số việc"),
            ("da_chot", "Việc đã chốt"),
            ("qua_han", "Việc quá hạn chưa xong"),
            ("tre_han", "Việc làm xong trễ hạn"),
            ("so_su_co", "Số sự cố"),
            ("gian_doan", "Tổng thời gian gián đoạn"),
            ("backup_dat", "Phần trăm lần backup đạt"),
        ],
        [
            ("tom_tat", "Bản tóm tắt sự cố", [_NUMBER, *_INCIDENT, *_BRIEF]),
            ("su_co", "Mọi sự cố trong tháng", [_NUMBER, *_INCIDENT]),
            (
                "viec_qua_han",
                "Việc quá hạn chưa xong",
                [
                    _NUMBER,
                    ("ten", "Tên việc"),
                    ("thiet_bi", "Thiết bị"),
                    ("dia_diem", "Địa điểm"),
                    ("han", "Hạn làm"),
                ],
            ),
            (
                "sua_nhieu",
                "Thiết bị phải sửa nhiều",
                [
                    _NUMBER,
                    ("thiet_bi", "Thiết bị"),
                    ("dia_diem", "Địa điểm"),
                    ("so_lan", "Số lần sửa"),
                    ("gan_nhat", "Lần gần nhất"),
                ],
            ),
            (
                "backup",
                "Kết quả từng job backup",
                [
                    _NUMBER,
                    ("job", "Tên job"),
                    ("nas", "NAS"),
                    ("so_lan", "Số lần chạy"),
                    ("dat", "Số lần đạt"),
                    ("dat_cuoi", "Lần đạt cuối"),
                ],
            ),
            (
                "sap_het_han",
                "Mục sắp hết hạn",
                [
                    _NUMBER,
                    ("ten", "Tên mục"),
                    ("dia_diem", "Địa điểm"),
                    ("ngay", "Ngày hết hạn"),
                    ("con_lai", "Còn lại"),
                ],
            ),
        ],
    ),
}


def known(kind):
    plain, groups = FIELDS[kind]
    return {name for name, _ in plain} | {
        f"{group}.{name}" for group, _, names in groups for name, _ in names
    }


def _moment(value):
    return f"{timezone.localtime(value):%H:%M %d/%m/%Y}" if value else ""


def _day(value):
    return f"{value:%d/%m/%Y}" if value else ""


def _made(user):
    return {"nguoi_lap": user.shown_name, "ngay_lap": _day(timezone.localdate())}


def _incident(incident):
    return {
        "ten": incident.title,
        "dia_diem": incident.site.name if incident.site else "",
        "muc": incident.get_level_display(),
        "bat_dau": _moment(incident.started_at),
        "het_luc": _moment(incident.ended_at) or "Chưa hết",
        "keo_dai": khoang(incident.lasted),
    }


def _brief(brief):
    return {
        "dien_bien": brief.what,
        "anh_huong": brief.impact or UNKNOWN,
        "nguyen_nhan": brief.cause or UNKNOWN,
        "xu_ly": brief.fix or UNKNOWN,
        "phong_ngua": brief.prevent or UNKNOWN,
    }


def of_brief(brief, user):
    incident = brief.incident
    return {
        **_incident(incident),
        **_brief(brief),
        "thiet_bi": incident.device.name if incident.device else "",
        "loai": incident.get_kind_display(),
        "nguoi_nhan": incident.acked_by.shown_name if incident.acked_by else "Chưa ai nhận",
        "nhan_luc": _moment(incident.acked_at),
        "nguoi_viet": brief.author.shown_name,
        **_made(user),
    }


def _numbered(rows):
    return [{"stt": number} | row for number, row in enumerate(rows, start=1)]


def of_month(report, note, user):
    percent = report.backup_percent
    return {
        "thang": f"{report.month:%m/%Y}",
        "dia_diem": report.place,
        **_made(user),
        "nhan_xet": note,
        "tong_viec": report.total,
        "da_chot": report.closed,
        "qua_han": report.overdue,
        "tre_han": report.closed_late,
        "so_su_co": len(report.incidents),
        "gian_doan": khoang(report.outage),
        "backup_dat": "Chưa có" if percent is None else f"{percent}%",
        "tom_tat": _numbered(_incident(b.incident) | _brief(b) for b in report.briefs),
        "su_co": _numbered(
            _incident(row) | {"keo_dai": khoang(row.inside.total_seconds())}
            for row in report.incidents
        ),
        "viec_qua_han": _numbered(
            {
                "ten": task.title,
                "thiet_bi": task.device.name if task.device else "",
                "dia_diem": task.site.name if task.site else "",
                "han": _day(task.due_on),
            }
            for task in report.overdue_tasks
        ),
        "sua_nhieu": _numbered(
            {
                "thiet_bi": row["device"].name,
                "dia_diem": row["device"].site.name,
                "so_lan": row["count"],
                "gan_nhat": _day(row["last"]),
            }
            for row in report.repaired
        ),
        "backup": _numbered(
            {
                "job": row["job"].name,
                "nas": row["place"],
                "so_lan": row["total"],
                "dat": row["good"],
                "dat_cuoi": _moment(row["last"]) or "Không có",
            }
            for row in report.backups
        ),
        "sap_het_han": _numbered(
            {
                "ten": item.name,
                "dia_diem": item.site.name if item.site else "Toàn công ty",
                "ngay": _day(item.day),
                "con_lai": item.text,
            }
            for item in report.expiring
        ),
    }


def trial(kind):
    """Số liệu giả để điền thử lúc tải mẫu lên."""
    plain, groups = FIELDS[kind]
    values = {name: text for name, text in plain}
    for group, _, names in groups:
        values[group] = [{name: text for name, text in names} for _ in range(2)]
    return values


def accept(kind, data):
    """Kiểm tra, điền thử file mẫu. Trả về (kiểu file, nội dung để lưu)."""
    form, parts = package.check(data)
    fill.check(form, parts, known(kind))
    package.check(fill.fill(form, parts, trial(kind)))
    return form, package.write(parts)


def render(kind, values):
    """Điền vào mẫu của công ty, chưa có mẫu thì dùng mẫu có sẵn. Trả về (kiểu file, nội dung)."""
    row = ReportTemplate.objects.filter(kind=kind).first()
    data = bytes(row.content) if row else samples.build(kind)
    form = row.format if row else package.WORD
    return form, fill.fill(form, package.read(data), values)
