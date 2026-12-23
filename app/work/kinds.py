from django.db import models


class Kind(models.TextChoices):
    """Bốn loại việc, dùng chung cho sổ việc, quy trình, kế hoạch."""

    CHECK = "check", "Kiểm tra"
    MAINTENANCE = "maintenance", "Bảo trì"
    REPAIR = "repair", "Sửa chữa"
    SUPPORT = "support", "Yêu cầu hỗ trợ"
