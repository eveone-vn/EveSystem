import logging

from django.core.management.base import BaseCommand
from django.utils import timezone

from audit.log import record
from audit.models import AuditEvent
from connect.ssh import SshProblem
from directory import ask, checks
from directory.models import Check
from vault.client import SecretLost, VaultProblem

log = logging.getLogger("eve.directory")


class Command(BaseCommand):
    help = "Làm một yêu cầu kiểm tra AD rồi thoát. Bộ chạy lệnh gọi, mỗi yêu cầu một tiến trình."

    def add_arguments(self, parser):
        parser.add_argument("pk")

    def handle(self, *args, pk, **options):
        check = Check.objects.select_related("device", "user").get(pk=pk)
        state, values = Check.State.FAILED, {}
        try:
            if note := checks.refusal(check):
                pass
            else:
                values = checks.work(check, ask.take_out(check.token, check.pk))
                state = Check.State.DONE
        except SecretLost:
            note = "Mật khẩu tạm đã hết hạn hoặc đã dùng, nhập lại"
        except (SshProblem, VaultProblem) as problem:
            note = str(problem)
        except Exception as error:
            # Không ghi nội dung lỗi, có thể kèm dữ liệu của AD.
            log.error("Kiểm tra AD hỏng (%s)", type(error).__name__)
            note = f"Lỗi trong EveSystem ({type(error).__name__}), xem nhật ký chay-lenh"
        values |= {"state": state, "note": note[:400], "token": "", "ended_at": timezone.now()}
        Check.objects.filter(pk=check.pk).update(**values)
        word = "đạt" if state == Check.State.DONE else f"không đạt. {note}"
        record(AuditEvent.Action.RUN, f"{check}: {word}", obj=check, actor=check.user)
