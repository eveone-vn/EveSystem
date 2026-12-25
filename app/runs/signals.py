from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from accounts.signals import password_changed

from . import grants
from .models import Grant


@receiver(user_logged_out)
def end_on_logout(request, **_):
    if request is not None and (login := request.session.session_key):
        grants.end(Grant.objects.filter(login=grants.mark_of(login)), "Đã đăng xuất")


@receiver(password_changed)
def end_on_new_password(user, **_):
    grants.end(Grant.objects.filter(user=user), "Đã đổi mật khẩu")
