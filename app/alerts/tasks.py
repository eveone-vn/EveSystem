"""Sự cố Khẩn cấp kéo dài thì tự tạo một việc trong Sổ việc."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from work.kinds import Kind as TaskKind
from work.models import Task

from .models import Incident, IncidentEvent, Level

WAIT = timedelta(minutes=15)


def _assignee(incident):
    if incident.acked_by:
        return incident.acked_by
    users = get_user_model().objects.filter(is_active=True)
    return users.order_by("-is_superuser", "pk").first()


def create_due(quiet):
    rows = Incident.objects.open().filter(
        level=Level.CRITICAL, had_task=False, started_at__lte=quiet.now - WAIT
    )
    for incident in rows.exclude(alerted_at=None).select_related("acked_by"):
        if quiet.maintenance_of(incident):
            continue
        assignee = _assignee(incident)
        if not assignee:
            return
        incident.task = Task.objects.create(
            kind=TaskKind.REPAIR,
            title=f"Xử lý sự cố: {incident.title}"[:200],
            device=incident.device,
            site=incident.site,
            assignee=assignee,
            due_on=timezone.localdate(quiet.now),
        )
        incident.had_task = True
        incident.save(update_fields=["task", "had_task"])
        incident.tell(
            IncidentEvent.Kind.TASK, "Đã tạo việc trong Sổ việc vì kéo dài quá 15 phút", quiet.now
        )
