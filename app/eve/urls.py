from django.urls import path

from accounts import views as accounts
from audit import views as audit
from core import views as core

urlpatterns = [
    path("", core.home, name="home"),
    path("dang-nhap", accounts.login_view, name="dang-nhap"),
    path("dang-nhap/ma", accounts.code_view, name="nhap-ma"),
    path("dang-nhap/cai-mfa", accounts.setup_view, name="cai-mfa"),
    path("dang-xuat", accounts.logout_view, name="dang-xuat"),
    path("cai-dat", audit.settings_view, name="cai-dat"),
    path("cai-dat/mat-khau", accounts.password_view, name="doi-mat-khau"),
    path("cai-dat/ma-du-phong", accounts.backup_codes_view, name="ma-du-phong"),
    path("cai-dat/nhat-ky.xlsx", audit.export_view, name="xuat-nhat-ky"),
    path("healthz", core.healthz, name="healthz"),
]
