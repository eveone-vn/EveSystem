from django.urls import path

from accounts import views as accounts
from audit import views as audit
from core import views as core
from expiry import views as expiry
from inventory import views as inventory
from monitor import views as monitor
from plans import views as plans
from reports import views as reports
from work import views as work

urlpatterns = [
    path("", core.home, name="home"),
    path("dang-nhap", accounts.login_view, name="dang-nhap"),
    path("dang-nhap/ma", accounts.code_view, name="nhap-ma"),
    path("dang-nhap/cai-mfa", accounts.setup_view, name="cai-mfa"),
    path("dang-xuat", accounts.logout_view, name="dang-xuat"),
    path("tim", work.search, name="tim"),
    path("ghi-nhanh", work.quick, name="ghi-nhanh"),
    path("cong-viec", work.task_list, name="viec-danh-sach"),
    path("cong-viec/<int:pk>", work.task_detail, name="viec"),
    path("cong-viec/<int:pk>/huy", work.task_cancel, name="viec-huy"),
    path("cong-viec/<int:pk>/anh", work.photo_add, name="anh-them"),
    path("buoc/<int:pk>", work.step_set, name="buoc"),
    path("anh/<uuid:pk>", work.photo_file, name="anh"),
    path("anh/<uuid:pk>/xoa", work.photo_delete, name="anh-xoa"),
    path("them", core.more, name="them"),
    path("thiet-bi", inventory.device_list, name="thiet-bi"),
    path("thiet-bi/them", inventory.device_edit, name="thiet-bi-them"),
    path("thiet-bi/<int:pk>", inventory.device_detail, name="thiet-bi-chi-tiet"),
    path("thiet-bi/<int:pk>/sua", inventory.device_edit, name="thiet-bi-sua"),
    path("thiet-bi/<int:pk>/trang-thai", inventory.device_retire, name="thiet-bi-trang-thai"),
    path("thiet-bi/<int:pk>/giam-sat", monitor.monitor_edit, name="giam-sat"),
    path("thiet-bi/<int:pk>/giam-sat/thu", monitor.monitor_try, name="giam-sat-thu"),
    path("thiet-bi/<int:pk>/giam-sat/bo-cai", monitor.monitor_agent, name="giam-sat-bo-cai"),
    path(
        "thiet-bi/<int:pk>/giam-sat/trang-thai", monitor.monitor_toggle, name="giam-sat-trang-thai"
    ),
    path("thiet-bi/nhap", inventory.import_upload, name="nhap-excel"),
    path("thiet-bi/nhap/mau.xlsx", inventory.import_template, name="nhap-excel-mau"),
    path("thiet-bi/nhap/<uuid:pk>", inventory.import_preview, name="nhap-excel-xem"),
    path("thiet-bi/nhap/<uuid:pk>/loi.xlsx", inventory.import_errors, name="nhap-excel-loi"),
    path("thiet-bi/nhap/<uuid:pk>/luu", inventory.import_confirm, name="nhap-excel-luu"),
    path("dia-diem", inventory.site_list, name="dia-diem"),
    path("dia-diem/them", inventory.site_edit, name="dia-diem-them"),
    path("dia-diem/<int:pk>/sua", inventory.site_edit, name="dia-diem-sua"),
    path("dia-diem/<int:pk>/xoa", inventory.site_delete, name="dia-diem-xoa"),
    path("ke-hoach", plans.plan_list, name="ke-hoach"),
    path("ke-hoach/them", plans.plan_edit, name="ke-hoach-them"),
    path("ke-hoach/<int:pk>/sua", plans.plan_edit, name="ke-hoach-sua"),
    path("ke-hoach/<int:pk>/trang-thai", plans.plan_toggle, name="ke-hoach-trang-thai"),
    path("quy-trinh", plans.procedure_list, name="quy-trinh"),
    path("quy-trinh/them", plans.procedure_edit, name="quy-trinh-them"),
    path("quy-trinh/<int:pk>", plans.procedure_list, name="quy-trinh-xem"),
    path("quy-trinh/<int:pk>/sua", plans.procedure_edit, name="quy-trinh-sua"),
    path("quy-trinh/<int:pk>/trang-thai", plans.procedure_toggle, name="quy-trinh-trang-thai"),
    path("het-han", expiry.expiry_list, name="het-han"),
    path("het-han/them", expiry.expiry_edit, name="het-han-them"),
    path("het-han/<int:pk>/sua", expiry.expiry_edit, name="het-han-sua"),
    path("het-han/<int:pk>/trang-thai", expiry.expiry_toggle, name="het-han-trang-thai"),
    path("het-han/<int:pk>/gia-han", expiry.renew, name="het-han-gia-han"),
    path("thiet-bi/<int:pk>/gia-han", expiry.renew, {"warranty": True}, name="bao-hanh-gia-han"),
    path("bao-cao", reports.monthly, name="bao-cao"),
    path("cai-dat", audit.settings_view, name="cai-dat"),
    path("cai-dat/snmp", monitor.account_list, name="snmp"),
    path("cai-dat/snmp/them", monitor.account_edit, name="snmp-them"),
    path("cai-dat/snmp/<uuid:pk>", monitor.account_edit, name="snmp-sua"),
    path("cai-dat/snmp/<uuid:pk>/xem", monitor.account_reveal, name="snmp-xem"),
    path("cai-dat/snmp/<uuid:pk>/xoa", monitor.account_delete, name="snmp-xoa"),
    path("cai-dat/mat-khau", accounts.password_view, name="doi-mat-khau"),
    path("cai-dat/ma-du-phong", accounts.backup_codes_view, name="ma-du-phong"),
    path("cai-dat/nhat-ky.xlsx", audit.export_view, name="xuat-nhat-ky"),
    path("cai-dat/backup", core.backup_now, name="backup-ngay"),
    path("cai-dat/giao-dien", core.look_save, name="giao-dien"),
    path("phien", core.session_check, name="phien"),
    path("healthz", core.healthz, name="healthz"),
]
