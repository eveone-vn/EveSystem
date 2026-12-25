"""Mở, đổi mức, đóng sự cố sau mỗi lượt xét."""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from backups.models import BackupJob
from monitor import forecast
from monitor.prometheus import PrometheusDown

from . import access_rules, backup_rules, notify
from .models import TOLD_ONCE, Incident, IncidentEvent, Kind, Level
from .rules import Finding, Review
from .snapshot import broken_collectors
from .words import opening

log = logging.getLogger("eve.alerts")

Event = IncidentEvent.Kind
PROMETHEUS = "prometheus"
# Prometheus khởi động lại mất khoảng 1 phút, chưa phải sự cố.
PATIENCE = timedelta(minutes=2)
# Dự báo dựa trên số liệu nhiều ngày nên không cần tính lại mỗi lượt.
FORECAST_EVERY = timedelta(hours=1)


class Engine:
    """Giữ trong bộ nhớ dự báo ổ đĩa, lúc Prometheus bắt đầu không trả lời."""

    def __init__(self):
        self.down_since = None
        self.forecasts, self.forecast_at = {}, None

    def _review(self, now):
        if not self.forecast_at or now - self.forecast_at >= FORECAST_EVERY:
            self.forecasts, self.forecast_at = forecast.of_devices(now=now), now
        return Review(now, self.forecasts)

    def run(self, now=None):
        now = now or timezone.now()
        try:
            # Đọc hết số liệu trước, xong mới mở giao dịch với cơ sở dữ liệu.
            review, broken = self._review(now), broken_collectors()
            self.down_since = None
        except PrometheusDown as error:
            self.down_since = self.down_since or now
            review, broken = None, None
            if now - self.down_since >= PATIENCE:
                broken = [PROMETHEUS]
            log.warning("Chưa đọc được số liệu: %s", error)
        with transaction.atomic():
            if broken is not None:
                _sync_collectors(broken, now)
            if review:
                _sync(review, now)
            _sync_backups(now)
            _sync_access(now)
            notify.release(now)


def _sync_collectors(broken, now):
    old = {row.item: row for row in Incident.objects.open().filter(kind=Kind.NO_DATA)}
    if PROMETHEUS in broken:
        # Không hỏi được Prometheus thì chưa biết các bộ thu khác đã chạy lại hay chưa.
        old = {name: row for name, row in old.items() if name == PROMETHEUS}
    for name in broken:
        if name not in old:
            finding = Finding(
                kind=Kind.NO_DATA,
                level=Level.CRITICAL,
                title=f"Không thu được số liệu, {name} không trả lời",
                item=name,
                since=PATIENCE,
            )
            _open(finding, now)
    for name, incident in old.items():
        if name not in broken:
            _close(incident, now)


def _sync_backups(now):
    old = {row.item: row for row in Incident.objects.open().filter(kind=Kind.BACKUP)}
    for job, finding in backup_rules.findings(now):
        incident = old.pop(finding.item, None)
        if not incident:
            _open(finding, now)
            continue
        _update(incident, finding, now)
        if incident.acked_at and job.last_at > incident.acked_at:
            # Đã nhận lần lỗi trước, đêm nay lại lỗi thì báo lại.
            _again(incident, f"Lần chạy mới nhất vẫn chưa đạt: {incident.title}", now)
    if old:
        watched = {f"job-{pk}" for pk in BackupJob.objects.watched().values_list("pk", flat=True)}
        for incident in old.values():
            gone = "" if incident.item in watched else "Job không còn được theo dõi"
            _close(incident, now, gone)


def _sync_access(now):
    """Truy cập đáng ngờ thì để mở tới khi có người nhận, dù người đó đã thoát ra."""
    found = access_rules.findings(now)
    for incident in Incident.objects.open().filter(kind__in=access_rules.KINDS):
        finding = found.pop(incident.key, None)
        if finding:
            _update(incident, finding, now)
        elif access_rules.is_off(incident):
            _close(incident, now, "Đã tắt loại cảnh báo này")
        elif incident.kind == Kind.LOGS:
            _close(incident, now)
        elif incident.acked_at:
            _close(incident, now, "Đã có người nhận, không thấy thêm")
    for finding in found.values():
        _open(finding, now)


def _sync(review, now):
    for key, finding in review.findings.items():
        incident = review.open.get(key)
        if incident:
            _update(incident, finding, now)
        else:
            _open(finding, now)
    for key, incident in review.open.items():
        if key in review.findings:
            continue
        if review.is_dropped(incident):
            _close(incident, now, "Thiết bị không còn được giám sát như lúc xảy ra sự cố")
        elif review.is_over(incident):
            _close(incident, now)


def _open(finding, now):
    incident = Incident.objects.create(
        kind=finding.kind,
        level=finding.level,
        title=finding.title[:300],
        device=finding.device,
        site=finding.site,
        item=finding.item,
        parts=list(finding.parts),
        behind=finding.behind,
        flows=list(finding.flows),
        started_at=now - finding.since,
    )
    incident.tell(Event.OPENED, opening(incident, finding), at=now)
    log.info("Mở sự cố %s: %s", incident.pk, incident.title)
    notify.alert(incident, now)


def _update(incident, finding, now):
    raised = incident.level == Level.WARNING and finding.level == Level.CRITICAL
    lowered = incident.level == Level.CRITICAL and finding.level == Level.WARNING
    added = [part for part in finding.parts if part not in incident.parts]
    changed = {
        name: value
        for name, value in (
            ("level", finding.level),
            ("title", finding.title[:300]),
            ("parts", list(finding.parts)),
            ("behind", finding.behind),
        )
        if getattr(incident, name) != value
    }
    if not changed:
        return
    for name, value in changed.items():
        setattr(incident, name, value)
    incident.save(update_fields=list(changed))
    if lowered:
        incident.tell(Event.LOWERED, f"Giảm xuống mức Cảnh báo: {incident.title}", at=now)
    if raised or added:
        text = f"Thêm {', '.join(added)}" if added else f"Tăng lên mức Khẩn cấp: {incident.title}"
        _again(incident, text, now)


def _again(incident, text, now):
    """Tình hình xấu hơn lúc bấm Đã nhận nên báo lại, nhắc lại từ đầu."""
    incident.tell(Event.RAISED, text[:500], at=now)
    incident.acked_at = incident.acked_by = None
    incident.save(update_fields=["acked_at", "acked_by"])
    notify.alert(incident, now)


def _close(incident, now, reason=""):
    incident.ended_at = now
    incident.remind_at = None
    incident.save(update_fields=["ended_at", "remind_at"])
    usual = "Đã hoạt động bình thường trở lại"
    if incident.kind == Kind.FLOW:
        usual = "Lưu lượng đã về mức thường"
    if incident.kind == Kind.LOGS:
        usual = "Nhật ký đã về mức thường"
    if incident.kind in TOLD_ONCE:
        usual = "Đã chạy đủ 1 giờ từ lúc khởi động lại"
    incident.tell(Event.ENDED, reason or usual, at=now)
    log.info("Hết sự cố %s: %s", incident.pk, incident.title)
    notify.ended(incident, now, silent=bool(reason))
