"""Backup thiết bị trước, sau mỗi phiên kết nối. Chạy trong container cong.

Container cong chỉ ghi yêu cầu vào ConfigRun rồi chờ. Nơi đọc thiết bị là container doc-cau-hinh.
"""

from datetime import timedelta

from django.utils import timezone

from configs import runner
from configs.models import ConfigRun
from inventory.models import Device

from .models import Session

# Thiết bị cấu hình dài mất hơn một phút mới đọc xong.
WAIT = timedelta(minutes=3)
# Vừa đọc xong thì dùng lại, đỡ phải chờ khi mở phiên thứ hai liền sau.
FRESH = timedelta(seconds=60)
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


def _fresh(session, now):
    """Bản vừa đọc xong mà từ lúc đó tới giờ chưa ai vào thiết bị."""
    others = Session.objects.filter(device=session.device).exclude(pk=session.pk)
    if others.live().exists():
        return None
    since = now - FRESH
    if last := others.exclude(ended_at=None).order_by("-ended_at").first():
        since = max(since, last.ended_at)
    runs = ConfigRun.objects.filter(device=session.device, what=What.CONFIG, asked_at__gte=since)
    return runs.filter(result__in=(Result.NEW, Result.SAME)).exclude(copy=None).first()


def before(session, now=None):
    """Yêu cầu backup của phiên này, None khi thiết bị chưa khai báo tài khoản tự đọc."""
    now = now or timezone.now()
    if not can_back_up(session.device):
        return None
    if done := _fresh(session, now):
        return ConfigRun.objects.create(
            device=session.device,
            why=Why.BEFORE,
            session=session,
            asked_by=session.user,
            asked_at=done.asked_at,
            done_at=done.done_at,
            result=Result.SAME,
            copy=done.copy,
        )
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
