from django.urls import path

from accounts import views as accounts
from audit import views as audit
from core import views as core
from inventory import views as inventory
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
    path("cong-viec/<int:pk>/anh", work.photo_add, name="anh-them"),
    path("anh/<uuid:pk>", work.photo_file, name="anh"),
    path("anh/<uuid:pk>/xoa", work.photo_delete, name="anh-xoa"),
    path("them", core.more, name="them"),
    path("thiet-bi", inventory.device_list, name="thiet-bi"),
    path("thiet-bi/them", inventory.device_edit, name="thiet-bi-them"),
    path("thiet-bi/<int:pk>", inventory.device_detail, name="thiet-bi-chi-tiet"),
    path("thiet-bi/<int:pk>/sua", inventory.device_edit, name="thiet-bi-sua"),
    path("thiet-bi/<int:pk>/trang-thai", inventory.device_retire, name="thiet-bi-trang-thai"),
    path("thiet-bi/nhap", inventory.import_upload, name="nhap-excel"),
    path("thiet-bi/nhap/mau.xlsx", inventory.import_template, name="nhap-excel-mau"),
    path("thiet-bi/nhap/<uuid:pk>", inventory.import_preview, name="nhap-excel-xem"),
    path("thiet-bi/nhap/<uuid:pk>/loi.xlsx", inventory.import_errors, name="nhap-excel-loi"),
    path("thiet-bi/nhap/<uuid:pk>/luu", inventory.import_confirm, name="nhap-excel-luu"),
    path("dia-diem", inventory.site_list, name="dia-diem"),
    path("dia-diem/them", inventory.site_edit, name="dia-diem-them"),
    path("dia-diem/<int:pk>/sua", inventory.site_edit, name="dia-diem-sua"),
    path("dia-diem/<int:pk>/xoa", inventory.site_delete, name="dia-diem-xoa"),
    path("cai-dat", audit.settings_view, name="cai-dat"),
    path("cai-dat/mat-khau", accounts.password_view, name="doi-mat-khau"),
    path("cai-dat/ma-du-phong", accounts.backup_codes_view, name="ma-du-phong"),
    path("cai-dat/nhat-ky.xlsx", audit.export_view, name="xuat-nhat-ky"),
    path("healthz", core.healthz, name="healthz"),
]
