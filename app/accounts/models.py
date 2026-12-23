from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Người dùng EveSystem.

    Tách riêng ngay từ đầu vì Django không cho đổi bảng người dùng dễ dàng về sau.
    """

    class Meta:
        verbose_name = "người dùng"
        verbose_name_plural = "người dùng"
