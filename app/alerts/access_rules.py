"""Chuyện đáng ngờ theo-doi đọc được từ nhật ký thiết bị thành sự cố. Không cần Prometheus."""

from journal.models import Alarm

from .models import AlertSettings, Kind, Level
from .quiet import Quiet
from .rules import Finding

What = Alarm.Kind
SWITCHES = {
    What.LOGIN: "has_login",
    What.GUESS: "has_guess",
    What.SOURCE: "has_source",
    What.BURST: "has_burst",
}
KINDS = (Kind.ACCESS, Kind.LOGS)


def _title(row):
    name = row.device.name if row.device else ""
    if row.kind == What.LOGIN:
        if row.is_urgent:
            return f"{name} bị sửa cấu hình từ máy lạ"
        return f"{name} có người đăng nhập từ máy lạ"
    if row.kind == What.GUESS:
        if row.is_urgent:
            return f"{name}, đăng nhập được sau nhiều lần sai mật khẩu"
        return f"{name} bị thử sai mật khẩu liên tục"
    if row.kind == What.SOURCE:
        return "Có nguồn lạ gửi nhật ký vào EveSystem"
    return f"{name or 'Một nguồn lạ'} gửi nhật ký tăng vọt"


def findings(now):
    """{(loại, mã thiết bị, mục): sự cố}. Loại đã tắt thì không có mặt."""
    setup, hours, found = AlertSettings.load(), Quiet(now).hours, {}
    for row in Alarm.objects.filter(until__gt=now).select_related("device__site"):
        if not getattr(setup, SWITCHES[row.kind]):
            continue
        is_login = row.kind == What.LOGIN
        # Ngoài giờ làm việc mà có người lạ vào thiết bị thì không để tới sáng.
        is_urgent = row.is_urgent or (is_login and not hours.opened_at(row.began_at))
        finding = Finding(
            kind=Kind.ACCESS if row.kind in (What.LOGIN, What.GUESS) else Kind.LOGS,
            level=Level.CRITICAL if is_urgent else Level.WARNING,
            title=_title(row),
            device=row.device,
            site=row.device.site if row.device else None,
            item=row.kind,
            since=now - row.began_at,
        )
        found[finding.key] = finding
    return found


def is_off(incident):
    return not getattr(AlertSettings.load(), SWITCHES[incident.item])
