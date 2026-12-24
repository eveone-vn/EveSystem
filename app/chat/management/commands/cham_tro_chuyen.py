from django.core.management.base import BaseCommand, CommandError

from assistant.models import AiSettings
from chat import exam


class Command(BaseCommand):
    help = "Chấm Trò chuyện bằng 30 câu trên dữ liệu bịa, dùng đúng cách kết nối, model đang chọn."

    def add_arguments(self, parser):
        parser.add_argument("--chi", type=int, nargs="+", help="Chỉ chạy câu có số này")

    def handle(self, *args, chi, **options):
        setup = AiSettings.load()
        if not setup.is_on:
            raise CommandError("AI đang tắt. Bật ở trang Kết nối AI")
        numbers = chi or range(1, len(exam.CASES) + 1)
        if not all(1 <= number <= len(exam.CASES) for number in numbers):
            raise CommandError(f"Số câu từ 1 tới {len(exam.CASES)}")
        passed = 0
        for number in numbers:
            case = exam.CASES[number - 1]
            problems, kept = exam.run(case)
            passed += not problems
            said = f"CHƯA ĐẠT: {'; '.join(problems)}" if problems else "đạt"
            self.stdout.write(f"{number:>2}. {case.name}: {said}")
        self.stdout.write(f"{setup.get_way_display()}, {kept.model}: {passed}/{len(numbers)} đạt")
