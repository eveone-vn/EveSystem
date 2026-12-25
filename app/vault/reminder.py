"""Kế hoạch mỗi quý: kiểm tra các bản cất khoá mở kho còn đúng."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from core.models import JobRun
from plans.models import Plan, Procedure, ProcedureVersion
from work.kinds import Kind

NAME = "Kiểm tra bản cất khoá mở kho mật khẩu"
DONE = "da-tao-nhac-khoa-kho"
STEPS = [
    "SSH vào VM, vào thư mục EveSystem",
    "Chạy scripts/khoa-kho.sh kiem-tra, nhập bản trong trình quản lý mật khẩu, phải báo ĐÚNG",
    "Chạy lại lệnh trên, nhập bản in trong tủ khoá, phải báo ĐÚNG",
    "Bản nào sai hoặc mất thì cất lại bằng scripts/khoa-kho.sh hien",
]


def plan_key_check():
    """Tạo đúng một lần, sau đó người dùng tự sửa. Chưa có Super Admin thì chờ."""
    owner = get_user_model().objects.filter(is_superuser=True, is_active=True).first()
    if owner is None or JobRun.objects.filter(name=DONE).exists():
        return
    now = timezone.now()
    today = timezone.localdate()
    with transaction.atomic():
        procedure = Procedure.objects.filter(name__iexact=NAME).first()
        if procedure is None:
            procedure = Procedure.objects.create(name=NAME, kind=Kind.CHECK)
            steps = [{"text": text, "required": True} for text in STEPS]
            ProcedureVersion.objects.create(procedure=procedure, number=1, steps=steps)
        # Lần đầu làm ngay hôm nay: chưa cất khoá ra ngoài VM thì hỏng VM là mất mọi mật khẩu.
        Plan.objects.create(
            name=NAME,
            kind=Kind.CHECK,
            procedure=procedure,
            cycle=Plan.Cycle.QUARTER,
            anchor=today,
            next_on=today,
            owner=owner,
            assignee=owner,
        )
        JobRun.objects.create(name=DONE, last_run_at=now, last_success_at=now)
