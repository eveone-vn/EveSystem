"""Mở, đổi mức, đóng sự cố sau mỗi lượt xét."""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from monitor.prometheus import PrometheusDown

from . import notify
from .models import Incident, IncidentEvent, Kind, Level
from .rules import Finding, Review
from .snapshot import broken_collectors
from .words import opening

log = logging.getLogger("eve.alerts")

Event = IncidentEvent.Kind
PROMETHEUS = "prometheus"
# Prometheus khởi động lại mất khoảng 1 phút, chưa phải sự cố.
PATIENCE = timedelta(minutes=2)


class Engine:
    """Giữ trong bộ nhớ lúc Prometheus bắt đầu không trả lời."""

    def __init__(self):
        self.down_since = None

    def run(self, now=None):
        now = now or timezone.now()
        try:
            # Đọc hết số liệu trước, xong mới mở giao dịch với cơ sở dữ liệu.
            review, broken = Review(now), broken_collectors()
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
            notify.release(now)


def _sync_collectors(broken, now):
    old = {row.item: row for row in Incident.objects.open().filter(kind=Kind.NO_DATA)}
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
        incident.tell(Event.RAISED, text[:500], at=now)
        # Tình hình xấu hơn lúc bấm Đã nhận nên báo lại, nhắc lại từ đầu.
        incident.acked_at = incident.acked_by = None
        incident.save(update_fields=["acked_at", "acked_by"])
        notify.alert(incident, now)


def _close(incident, now, reason=""):
    incident.ended_at = now
    incident.remind_at = None
    incident.save(update_fields=["ended_at", "remind_at"])
    incident.tell(Event.ENDED, reason or "Đã hoạt động bình thường trở lại", at=now)
    log.info("Hết sự cố %s: %s", incident.pk, incident.title)
    notify.ended(incident, now, silent=bool(reason))
