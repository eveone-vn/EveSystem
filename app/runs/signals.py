from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from . import grants
from .models import Grant


@receiver(user_logged_out)
def end_on_logout(request, **_):
    if request is not None and (login := request.session.session_key):
        grants.end(Grant.objects.filter(login=login), "Đã đăng xuất")
