from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from audit.tracking import audited


def https_only(value):
    """Người khác bấm vào địa chỉ này nên chỉ nhận trang https bình thường."""
    try:
        found = urlsplit(value)
        is_fine = found.scheme == "https" and found.hostname and "@" not in found.netloc
    except ValueError:
        is_fine = False
    if not is_fine:
        raise ValidationError("Địa chỉ phải bắt đầu bằng https://")


class Choice(models.Model):
    """Robot của từng tài khoản: có hiện không, gồm nút nào, thứ tự ra sao."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    is_on = models.BooleanField("hiện robot", default=True)
    # Mã các nút theo thứ tự. None là chưa chọn gì, dùng thứ tự sẵn có.
    buttons = models.JSONField("nút nhanh", null=True, blank=True)

    class Meta:
        verbose_name = "tuỳ chọn Trợ lý Eve"
        verbose_name_plural = "tuỳ chọn Trợ lý Eve"

    def __str__(self):
        return str(self.user)


@audited()
class Contact(models.Model):
    """Nơi liên hệ khi cần người hỗ trợ, chỉ có một dòng. Ô nào trống thì không hiện."""

    mail = models.EmailField("email", blank=True, default="info@eveone.vn")
    fanpage = models.CharField(
        "Fanpage",
        max_length=200,
        blank=True,
        default="https://www.facebook.com/eveone.vn",
        validators=[https_only],
    )
    zalo = models.CharField(
        "Zalo",
        max_length=200,
        blank=True,
        default="https://zalo.me/0813333656",
        validators=[https_only],
    )

    class Meta:
        verbose_name = "nơi liên hệ"
        verbose_name_plural = "nơi liên hệ"

    def __str__(self):
        return "của Trợ lý Eve"

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]
