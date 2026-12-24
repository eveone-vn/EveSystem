"""Backup thiết bị trước, sau mỗi phiên kết nối. Chạy trong container cong.

Container cong chỉ ghi yêu cầu vào ConfigRun rồi chờ. Nơi đọc thiết bị là container doc-cau-hinh.
"""

from datetime import timedelta

from django.utils import timezone

from configs import runner
from configs.models import ConfigRun
from inventory.models import Device

# Thiết bị cấu hình dài mất hơn một phút mới đọc xong.
WAIT = timedelta(minutes=3)
# Lần backup lỗi còn hiệu lực để mở khẩn cấp.
FAILED = timedelta(minutes=30)
UPLOADED = timedelta(hours=24)
NO_ANSWER = "Chờ 3 phút chưa backup xong, container doc-cau-hinh có thể đang dừng"

What, Why, Result = ConfigRun.What, ConfigRun.Why, ConfigRun.Result


def can_back_up(device):
    return runner.accounts().filter(device=device).exists()


def lacks(device, now=None):
    """Thiết bị mạng mà EveSystem không có cách nào backup: muốn vào phải mở khẩn cấp."""
    if device.kind not in Device.NETWORK or can_back_up(device):
        return False
    # Loại chưa đọc tự động được, ví dụ UniFi Controller, thì file nạp tay còn mới là đủ.
    since = (now or timezone.now()) - UPLOADED
    return not device.configs.filter(taken_at__gte=since).exists()


def before(session):
    """Yêu cầu backup của phiên này, None khi thiết bị chưa khai báo tài khoản tự đọc.

    Luôn đọc mới, không dùng lại bản vừa đọc: có người sửa thẳng trên thiết bị ở giữa thì thay đổi
    của họ sẽ bị tính cho phiên này.
    """
    if not can_back_up(session.device):
        return None
    return runner.ask(session.device, Why.BEFORE, user=session.user, session=session)


def after(session):
    """Phiên vừa đóng, đọc lại để biết đã đổi gì."""
    if can_back_up(session.device):
        runner.ask(session.device, Why.AFTER, user=session.user, session=session)


def failed(device, now=None):
    """Lần backup trước phiên gần nhất, chỉ khi nó lỗi. Có nó thì mới được mở khẩn cấp."""
    now = now or timezone.now()
    runs = ConfigRun.objects.filter(device=device, why=Why.BEFORE, session__isnull=False)
    run = runs.first()
    if run is None or now - run.asked_at > FAILED:
        return None
    if run.done_at is None:
        run.error = NO_ANSWER
        return run if now - run.asked_at > WAIT else None
    return run if run.result == Result.ERROR else None
