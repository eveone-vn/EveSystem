import uuid
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device
from playbooks.models import Playbook, PlaybookVersion
from playbooks.rules import Level, Platform

from . import seal


class GrantQuerySet(models.QuerySet):
    def open(self, now=None):
        return self.filter(ended_at=None, expires_at__gt=now or timezone.now())


class Grant(models.Model):
    """Phiên cấp quyền: đã nhập mã MFA cho đúng những thiết bị này, đúng mức này, tới giờ này."""

    MINUTES = [
        (30, "30 phút"),
        (15, "15 phút"),
        (60, "1 giờ"),
        (120, "2 giờ"),
        (240, "4 giờ"),
        (480, "8 giờ"),
    ]
    LONG = 120

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    devices = models.ManyToManyField(Device, related_name="+")
    level = models.CharField("mức", max_length=10, choices=Level.choices)
    starts_at = models.DateTimeField("từ", default=timezone.now)
    expires_at = models.DateTimeField("tới")
    # Đăng xuất là mất quyền nên phải biết quyền này thuộc phiên đăng nhập nào. Chỉ giữ mã băm
    # của mã phiên, đọc được bảng này cũng không vào được phiên của ai.
    login = models.CharField(max_length=64)
    signature = models.CharField(max_length=64)
    # Mã vào kho chỉ mở được mật khẩu quản trị của các thiết bị trên. Trang web không giải mã được.
    token = models.TextField(blank=True)
    ended_at = models.DateTimeField("kết thúc", null=True)
    end_reason = models.CharField("kết thúc vì", max_length=100, blank=True)

    objects = GrantQuerySet.as_manager()

    class Meta:
        verbose_name = "phiên cấp quyền"
        verbose_name_plural = "phiên cấp quyền"
        ordering = ["-starts_at"]

    def __str__(self):
        return (
            f"{self.get_level_display().lower()}, {', '.join(d.name for d in self.devices.all())}"
        )

    @property
    def is_open(self):
        return self.ended_at is None and self.expires_at > timezone.now()

    @property
    def facts(self):
        return {
            "id": str(self.pk),
            "user": self.user_id,
            "devices": sorted(self.devices.values_list("pk", flat=True)),
            "level": self.level,
            "from": self.starts_at.isoformat(),
            "to": self.expires_at.isoformat(),
            "login": self.login,
            "token": self.token,
        }

    @property
    def is_signed(self):
        return seal.is_signed("quyen", self.facts, self.signature)


@audited(ignore=("next_at",))
class Schedule(models.Model):
    """Lịch chạy kịch bản chỉ đọc. Dùng tài khoản Đọc cấu hình nên không cần cấp quyền."""

    class Cycle(models.TextChoices):
        HOUR = "hour", "Mỗi giờ"
        DAY = "day", "Mỗi ngày"
        WEEK = "week", "Mỗi tuần"

    WEEKDAYS = list(enumerate(("Hai", "Ba", "Tư", "Năm", "Sáu", "Bảy", "Chủ nhật")))

    playbook = models.ForeignKey(
        Playbook, verbose_name="kịch bản", on_delete=models.PROTECT, related_name="schedules"
    )
    values = models.JSONField("giá trị đã nhập", default=dict)
    devices = models.ManyToManyField(Device, verbose_name="thiết bị", related_name="+")
    cycle = models.CharField("lặp lại", max_length=5, choices=Cycle.choices, default=Cycle.DAY)
    at = models.TimeField("lúc", default=time(7))
    weekday = models.PositiveSmallIntegerField("thứ", choices=WEEKDAYS, default=0)
    is_on = models.BooleanField("đang bật", default=True)
    next_at = models.DateTimeField("lần tới")

    class Meta:
        verbose_name = "lịch chạy"
        verbose_name_plural = "lịch chạy"
        ordering = ["next_at"]

    def __str__(self):
        return f"{self.playbook}, {self.when}"

    @property
    def when(self):
        if self.cycle == self.Cycle.HOUR:
            return f"mỗi giờ, phút {self.at:%M}"
        day = "mỗi ngày"
        if self.cycle == self.Cycle.WEEK:
            name = self.get_weekday_display()
            day = f"mỗi {'thứ ' if self.weekday < 6 else ''}{name}"
        return f"{self.at:%H:%M} {day}"

    def after(self, now):
        """Lần chạy kế tiếp sau mốc này."""
        here = timezone.localtime(now)
        if self.cycle == self.Cycle.HOUR:
            found = here.replace(minute=self.at.minute, second=0, microsecond=0)
            return found if found > here else found + timedelta(hours=1)
        found = timezone.make_aware(datetime.combine(here.date(), self.at))
        if self.cycle == self.Cycle.WEEK:
            found += timedelta(days=(self.weekday - here.weekday()) % 7)
        step = 7 if self.cycle == self.Cycle.WEEK else 1
        return found if found > here else found + timedelta(days=step)


class RunQuerySet(models.QuerySet):
    def live(self):
        return self.filter(state__in=Run.LIVE)


class Run(models.Model):
    """Một lần chạy. Lệnh từng thiết bị nằm ở Target, từng việc đã làm nằm ở Event."""

    class Kind(models.TextChoices):
        PLAY = "chay", "Chạy kịch bản"
        UNDO = "hoan-tac", "Hoàn tác"

    class State(models.TextChoices):
        WAITING = "waiting", "Đang chờ"
        RUNNING = "running", "Đang chạy"
        DONE = "done", "Đạt"
        FAILED = "failed", "Không đạt"
        STOPPED = "stopped", "Đã dừng"

    LIVE = (State.WAITING, State.RUNNING)
    # Duyệt rồi mà quá lâu chưa chạy thì thôi, tình trạng thiết bị có thể đã khác.
    START_WITHIN = timedelta(minutes=5)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PLAY)
    version = models.ForeignKey(PlaybookVersion, on_delete=models.PROTECT, related_name="runs")
    digest = models.CharField(max_length=64)
    level = models.CharField("mức", max_length=10, choices=Level.choices)
    values = models.JSONField("giá trị đã nhập", default=dict)
    undo_of = models.ForeignKey(
        "runs.Target", on_delete=models.PROTECT, related_name="undone_by", null=True
    )
    grant = models.ForeignKey(Grant, on_delete=models.PROTECT, related_name="runs", null=True)
    schedule = models.ForeignKey(
        Schedule, on_delete=models.SET_NULL, related_name="runs", null=True
    )
    change = models.ForeignKey(
        "changes.Change",
        verbose_name="phiếu thay đổi",
        on_delete=models.PROTECT,
        related_name="playbook_runs",
        null=True,
    )
    # Trống nghĩa là chạy theo lịch.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    from_ai = models.BooleanField("AI đề xuất", default=False)
    asked_at = models.DateTimeField("yêu cầu lúc", default=timezone.now)
    signature = models.CharField(max_length=64, blank=True)
    # Ngăn tạm chứa mật khẩu nhập cho đúng lần này, chỉ kịch bản Active Directory có.
    token = models.TextField(blank=True)

    state = models.CharField(max_length=10, choices=State.choices, default=State.WAITING)
    stop_asked = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    note = models.CharField(max_length=300, blank=True)

    objects = RunQuerySet.as_manager()

    class Meta:
        verbose_name = "lần chạy"
        verbose_name_plural = "lần chạy"
        ordering = ["-asked_at"]
        indexes = [models.Index(fields=["-asked_at"], name="run_newest")]

    def __str__(self):
        name = self.version.content["name"]
        return f"Hoàn tác {name}" if self.kind == self.Kind.UNDO else name

    def get_absolute_url(self):
        return reverse("lan-chay", args=[self.pk])

    @property
    def answers(self):
        """Giá trị đã nhập, kèm câu hỏi của từng ô."""
        labels = {field["key"]: field["label"] for field in self.version.content["inputs"]}
        return [(labels.get(key, key), value) for key, value in self.values.items()]

    @property
    def is_live(self):
        return self.state in self.LIVE

    @property
    def is_change(self):
        return self.level == Level.CHANGE

    @property
    def facts(self):
        return {
            "id": str(self.pk),
            "kind": self.kind,
            "digest": self.digest,
            "level": self.level,
            "values": self.values,
            "undo_of": self.undo_of_id,
            "grant": str(self.grant_id),
            "change": self.change_id,
            "user": self.user_id,
            "at": self.asked_at.isoformat(),
            "targets": [
                [target.device_id, target.platform, target.lines] for target in self.targets.all()
            ],
        }

    @property
    def is_signed(self):
        return seal.is_signed("chay", self.facts, self.signature)


class Target(models.Model):
    """Một thiết bị trong lần chạy, kèm đúng từng chữ sẽ gửi tới thiết bị đó."""

    class State(models.TextChoices):
        WAITING = "waiting", "Chưa tới"
        RUNNING = "running", "Đang chạy"
        DONE = "done", "Đạt"
        FAILED = "failed", "Không đạt"
        BACK = "back", "Đã về như cũ"
        LEFT = "left", "Còn thay đổi"
        SKIPPED = "skipped", "Không chạy"

    run = models.ForeignKey(Run, on_delete=models.PROTECT, related_name="targets")
    position = models.PositiveSmallIntegerField()
    device = models.ForeignKey(Device, on_delete=models.PROTECT, related_name="run_targets")
    platform = models.CharField(max_length=20, choices=Platform.choices)
    # [{"title", "command", "expect", "value", "undo", "no_undo", "level"}]
    lines = models.JSONField()

    state = models.CharField(max_length=10, choices=State.choices, default=State.WAITING)
    note = models.CharField(max_length=300, blank=True)
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    before = models.ForeignKey(
        "configs.ConfigCopy", on_delete=models.SET_NULL, related_name="+", null=True
    )
    after = models.ForeignKey(
        "configs.ConfigCopy", on_delete=models.SET_NULL, related_name="+", null=True
    )

    class Meta:
        verbose_name = "thiết bị trong lần chạy"
        verbose_name_plural = "thiết bị trong lần chạy"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["run", "position"], name="run_target_order"),
            models.UniqueConstraint(fields=["run", "device"], name="run_target_device"),
        ]

    def __str__(self):
        return f"{self.run} trên {self.device}"


class Event(models.Model):
    """Một việc đã làm trên thiết bị. Cơ sở dữ liệu chỉ cho thêm, không cho sửa, xoá.

    Mỗi lệnh có hai dòng: SENT ghi trước khi gửi, OK hoặc BAD ghi sau khi thiết bị trả lời. Mất điện
    giữa chừng thì vẫn biết lệnh nào đã gửi mà chưa rõ kết quả.
    """

    class Kind(models.TextChoices):
        SENT = "sent", "Đã gửi"
        OK = "ok", "Đạt"
        BAD = "bad", "Không đạt"
        NOTE = "note", "Ghi chú"
        BACK = "back", "Thiết bị đã tự về như cũ"

    target = models.ForeignKey(Target, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=5, choices=Kind.choices)
    # Thứ tự bước trong Target.lines, trống là việc của EveSystem, ví dụ sao lưu.
    step = models.PositiveSmallIntegerField(null=True)
    is_undo = models.BooleanField(default=False)
    command = models.TextField(blank=True)
    # Đã che mật khẩu, khoá.
    text = models.TextField(blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "việc đã làm trên thiết bị"
        verbose_name_plural = "việc đã làm trên thiết bị"
        ordering = ["pk"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.command or self.text}"[:100]


class Proof(models.Model):
    """Hồ sơ thử một hãng. Hồ sơ mới nhất của hãng quyết định có được chạy lệnh thay đổi không."""

    platform = models.CharField("hãng", max_length=20, choices=Platform.choices)
    model = models.CharField("model", max_length=100)
    firmware = models.CharField("firmware", max_length=100)
    tested_on = models.DateField("ngày thử")
    is_good = models.BooleanField("thử đạt")
    note = models.TextField("kết quả thử", max_length=2000)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    signature = models.CharField(max_length=64)

    class Meta:
        verbose_name = "hồ sơ thử hãng"
        verbose_name_plural = "hồ sơ thử hãng"
        ordering = ["-pk"]

    def __str__(self):
        return f"{self.get_platform_display()}, {self.model}, {self.firmware}"

    @property
    def facts(self):
        return {
            "platform": self.platform,
            "model": self.model,
            "firmware": self.firmware,
            "on": self.tested_on.isoformat(),
            "good": self.is_good,
            "note": self.note,
            "user": self.user_id,
            "at": self.created_at.isoformat(),
        }

    @property
    def is_signed(self):
        return seal.is_signed("ho-so", self.facts, self.signature)


class Brake(models.Model):
    """Phanh chung, một dòng duy nhất. Đã kéo thì mọi lần chạy yêu cầu trước đó đều bị dừng."""

    pulled_at = models.DateTimeField(null=True)
    pulled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )

    class Meta:
        verbose_name = "dừng khẩn cấp"
        verbose_name_plural = "dừng khẩn cấp"

    def __str__(self):
        return "dừng khẩn cấp"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)
