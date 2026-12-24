import time

from django.core.management.base import BaseCommand, CommandError

from assistant import exam
from assistant.models import AiSettings, Ask

LONGEST = 9 * 60


class Command(BaseCommand):
    help = "Chấm AI bằng 20 tình huống bịa, dùng đúng cách kết nối, model đang chọn."

    def add_arguments(self, parser):
        parser.add_argument("--chi", type=int, nargs="+", help="Chỉ chạy tình huống có số này")

    def handle(self, *args, chi, **options):
        setup = AiSettings.load()
        if not setup.is_on:
            raise CommandError("AI đang tắt. Bật ở trang Kết nối AI")
        numbers = chi or range(1, len(exam.CASES) + 1)
        if not all(1 <= number <= len(exam.CASES) for number in numbers):
            raise CommandError(f"Số tình huống từ 1 tới {len(exam.CASES)}")
        passed = 0
        for number in numbers:
            case = exam.CASES[number - 1]
            ask = self._run(case)
            problems = exam.grade(case, ask)
            passed += not problems
            said = f"CHƯA ĐẠT: {'; '.join(problems)}" if problems else "đạt"
            self.stdout.write(f"{number:>2}. {case.name}: {said}")
        self.stdout.write(f"{setup.get_way_display()}, {ask.model}: {passed}/{len(numbers)} đạt")

    def _run(self, case):
        """Bộ trợ lý hỏi, lệnh này chỉ chờ, nên trần tiền, nút tắt AI vẫn áp dụng."""
        ask = exam.question(case)
        ask.save()
        for _ in range(LONGEST):
            ask.refresh_from_db()
            if not ask.is_busy:
                return ask
            time.sleep(1)
        Ask.objects.filter(pk=ask.pk).delete()
        raise CommandError("Bộ trợ lý không trả lời. Xem: docker compose logs tro-ly")
