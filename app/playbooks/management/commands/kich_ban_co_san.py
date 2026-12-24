from django.core.management.base import BaseCommand

from playbooks.starter import install


class Command(BaseCommand):
    help = "Thêm, cập nhật các kịch bản có sẵn. Chạy lại nhiều lần không sao."

    def handle(self, **options):
        added = install()
        names = ", ".join(playbook.name for playbook in added)
        self.stdout.write(f"Kịch bản có sẵn chờ duyệt: {names}" if added else "Kịch bản có sẵn: đủ")
