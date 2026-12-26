from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from access.catalog import VIEW
from access.rights import NOWHERE, rights_of
from accounts.roles import allows
from audit.tracking import audited


class HandoverQuerySet(models.QuerySet):
    def waiting(self):
        return self.filter(received_at=None)

    def received(self):
        return self.filter(received_at__isnull=False)


@audited(ignore=("summary",))
class Handover(models.Model):
    """Một lần giao ca. Người nhận đã xác nhận thì phiếu không đổi được nữa.

    Người đang trực là người nhận của phiếu mới nhất đã xác nhận, xem on_duty().
    """

    # Không có người giao: người nhận tự vào ca, ví dụ ca đầu tiên hoặc ca trước quên giao.
    giver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người giao",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        editable=False,
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người nhận",
        on_delete=models.PROTECT,
        related_name="+",
    )
    note = models.TextField("dặn ca sau", max_length=4000, blank=True)
    began_at = models.DateTimeField("ca bắt đầu lúc", editable=False)
    given_at = models.DateTimeField("giao lúc", default=timezone.now, editable=False)
    received_at = models.DateTimeField("nhận lúc", null=True, editable=False)
    # EveSystem tự gom lúc giao, giữ nguyên để về sau xem lại đúng những gì đã giao.
    summary = models.JSONField("việc trong ca", default=list, editable=False)

    objects = HandoverQuerySet.as_manager()

    class Meta:
        verbose_name = "phiếu giao ca"
        verbose_name_plural = "phiếu giao ca"
        ordering = ["-id"]
        constraints = [
            # Mỗi lúc chỉ có một phiếu chờ nhận, nếu không sẽ không biết ai đang trực.
            models.UniqueConstraint(
                fields=["received_at"],
                name="one_handover_waiting",
                condition=models.Q(received_at=None),
                nulls_distinct=False,
            ),
            models.CheckConstraint(
                name="handover_two_people",
                condition=models.Q(giver=None) | ~models.Q(giver=models.F("receiver")),
            ),
        ]

    def __str__(self):
        at = timezone.localtime(self.given_at)
        return f"giao ca {at:%H:%M %d/%m/%Y}"

    def get_absolute_url(self):
        return reverse("giao-ca-xem", args=[self.pk])

    def is_for(self, user):
        """Lời dặn, việc trong ca có tên thiết bị của nơi người giao phụ trách, nên chỉ người giao,
        người nhận, người xem được mọi chi nhánh đọc được.
        """
        return user.pk in (self.giver_id, self.receiver_id) or (
            rights_of(user).level("gc", NOWHERE) >= VIEW
        )

    def parts(self, user):
        """Các phần người này được xem. Phiếu thay đổi, cấu hình cần quyền riêng."""
        return [part for part in self.summary if not part["admin"] or allows(user, "td")]


def on_duty():
    """Phiếu nhận ca mới nhất: .receiver là người đang trực, .received_at là vào ca từ lúc nào."""
    return Handover.objects.received().select_related("receiver").order_by("-received_at").first()


def waiting():
    return Handover.objects.waiting().select_related("giver", "receiver").first()
