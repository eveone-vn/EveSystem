"""File Word mẫu có sẵn, dùng khi công ty chưa tải mẫu riêng. Cũng là file để tải về sửa lại."""

from .models import ReportTemplate
from .word import line, pack, table


def _brief():
    facts = [
        ("Sự cố", "{{ten}}"),
        ("Thiết bị", "{{thiet_bi}}"),
        ("Địa điểm", "{{dia_diem}}"),
        ("Mức", "{{muc}}"),
        ("Bắt đầu", "{{bat_dau}}"),
        ("Hết lúc", "{{het_luc}}"),
        ("Kéo dài", "{{keo_dai}}"),
        ("Người nhận xử lý", "{{nguoi_nhan}}"),
    ]
    parts = [
        ("Diễn biến", "{{dien_bien}}"),
        ("Ảnh hưởng", "{{anh_huong}}"),
        ("Nguyên nhân", "{{nguyen_nhan}}"),
        ("Đã xử lý", "{{xu_ly}}"),
        ("Phòng ngừa", "{{phong_ngua}}"),
    ]
    return "".join(
        [
            line("Báo cáo tóm tắt sự cố", "Title"),
            line("Ngày lập {{ngay_lap}}, người viết {{nguoi_viet}}"),
            table(facts, (3, 9), head_row=False, head_column=True),
            *(line(title, "Heading1") + line(text) for title, text in parts),
        ]
    )


def _month():
    numbers = [
        ("Tổng số việc", "{{tong_viec}}"),
        ("Đã chốt", "{{da_chot}}"),
        ("Quá hạn chưa xong", "{{qua_han}}"),
        ("Làm xong trễ hạn", "{{tre_han}}"),
        ("Số sự cố", "{{so_su_co}}"),
        ("Gián đoạn", "{{gian_doan}}"),
        ("Lần backup đạt", "{{backup_dat}}"),
    ]

    def rows(group, columns):
        return [
            [title for title, _ in columns],
            [f"{{{{{group}.{name}}}}}" for _, name in columns],
        ]

    briefs = rows(
        "tom_tat",
        [
            ("Sự cố", "ten"),
            ("Bắt đầu", "bat_dau"),
            ("Kéo dài", "keo_dai"),
            ("Nguyên nhân", "nguyen_nhan"),
            ("Đã xử lý", "xu_ly"),
            ("Phòng ngừa", "phong_ngua"),
        ],
    )
    incidents = rows(
        "su_co",
        [
            ("STT", "stt"),
            ("Sự cố", "ten"),
            ("Địa điểm", "dia_diem"),
            ("Mức", "muc"),
            ("Bắt đầu", "bat_dau"),
            ("Kéo dài", "keo_dai"),
        ],
    )
    late = rows(
        "viec_qua_han",
        [("Việc", "ten"), ("Thiết bị", "thiet_bi"), ("Địa điểm", "dia_diem"), ("Hạn", "han")],
    )
    backup = rows(
        "backup",
        [("Job", "job"), ("NAS", "nas"), ("Số lần", "so_lan"), ("Đạt", "dat")]
        + [("Lần đạt cuối", "dat_cuoi")],
    )
    ending = rows(
        "sap_het_han",
        [("Mục", "ten"), ("Địa điểm", "dia_diem"), ("Hết hạn", "ngay"), ("Còn lại", "con_lai")],
    )
    return "".join(
        [
            line("Báo cáo IT tháng {{thang}}", "Title"),
            line("{{dia_diem}}. Ngày lập {{ngay_lap}}, người lập {{nguoi_lap}}"),
            line("Nhận xét của IT", "Heading1"),
            line("{{nhan_xet}}"),
            line("Tổng quan", "Heading1"),
            table(numbers, (6, 6), head_row=False, head_column=True),
            line("Tóm tắt sự cố", "Heading1"),
            table(briefs, (5, 3, 3, 5, 5, 5)),
            line("Mọi sự cố trong tháng", "Heading1"),
            table(incidents, (2, 8, 4, 4, 4, 4)),
            line("Việc quá hạn chưa xong", "Heading1"),
            table(late, (8, 5, 5, 3)),
            line("Backup", "Heading1"),
            table(backup, (7, 5, 3, 3, 5)),
            line("Mục sắp hết hạn", "Heading1"),
            table(ending, (8, 5, 4, 4)),
        ]
    )


_BODIES = {ReportTemplate.Kind.BRIEF: _brief, ReportTemplate.Kind.MONTHLY: _month}


def build(kind):
    return pack(_BODIES[kind]())
