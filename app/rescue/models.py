from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from audit.tracking import audited

WRITTEN = (
    *("state", "error", "state_at", "new_kind", "new_key", "linked_at"),
    *("code", "code_url", "code_until", "asked_at", "last_ok", "told_at"),
)


class Rescue(models.Model):
    """Cài đặt bản cứu hộ, chỉ có một dòng. Mật khẩu nằm trong kho mật khẩu."""

    PASSWORD = "he-thong/cuu-ho"  # noqa: S105 (đường dẫn trong kho, không phải mật khẩu)

    password_at = models.DateTimeField("đặt mật khẩu lúc", null=True)
    password_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    # Mã băm của mật khẩu, để biết bản đang cất có đúng không. Không tính ngược ra được.
    password_hash = models.CharField(max_length=200, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "cài đặt bản cứu hộ"
        verbose_name_plural = "cài đặt bản cứu hộ"

    def __str__(self):
        return "bản cứu hộ"

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]


class Archive(models.Model):
    """Một file 7z chứa bản mới nhất của mọi thiết bị. Trong ngày có bản mới thì đóng lại."""

    KEEP = 14

    name = models.CharField("tên file", max_length=100, unique=True)
    # built_at là lúc bắt đầu đóng: bản cấu hình đọc được sau lúc này chưa chắc có trong file.
    built_at = models.DateTimeField("đóng lúc")
    done_at = models.DateTimeField("đóng xong lúc", default=timezone.now)
    size = models.BigIntegerField("dung lượng")
    devices = models.PositiveIntegerField("số thiết bị")

    class Meta:
        verbose_name = "file cứu hộ"
        verbose_name_plural = "file cứu hộ"
        ordering = ["-built_at"]

    def __str__(self):
        return self.name


@audited(ignore=WRITTEN)
class Place(models.Model):
    """Một nơi chép ra ngoài: Synology, Google Drive.

    Trang web ghi khai báo, container của nơi đó ghi kết quả vào các cột WRITTEN.
    """

    class Kind(models.TextChoices):
        NAS = "nas", "Synology"
        DRIVE = "drive", "Google Drive"

    class State(models.TextChoices):
        OFF = "tat", "Chưa bật"
        TRY = "thu", "Đang kết nối"
        KEY = "khoa", "Chờ xác nhận khoá máy chủ"
        CODE = "ma", "Chờ nhập mã ở Google"
        GOOD = "tot", "Đã kết nối"
        BAD = "loi", "Lỗi"

    # Quá thời gian này chưa có kết quả là container đã dừng.
    LATE = timedelta(minutes=2)
    # Quá thời gian này chưa chép xong lần nào thì coi là cũ.
    OLD = timedelta(hours=26)

    kind = models.CharField(primary_key=True, max_length=5, choices=Kind.choices)
    is_on = models.BooleanField("đang bật", default=False)
    has_repo = models.BooleanField("chép cả backup hằng ngày của EveSystem", default=True)
    # Synology
    host = models.CharField("địa chỉ Synology", max_length=100, blank=True)
    port = models.PositiveIntegerField("cổng SFTP", default=22)
    username = models.CharField("tài khoản", max_length=64, blank=True)
    folder = models.CharField("thư mục", max_length=200, blank=True)
    key_kind = models.CharField("loại khoá máy chủ", max_length=64, blank=True)
    key_text = models.CharField("khoá máy chủ", max_length=2000, blank=True)
    new_kind = models.CharField(max_length=64, blank=True)
    new_key = models.CharField(max_length=2000, blank=True)
    # Google Drive
    client_id = models.CharField("Client ID", max_length=200, blank=True)
    linked_at = models.DateTimeField(null=True)
    code = models.CharField(max_length=40, blank=True)
    code_url = models.CharField(max_length=200, blank=True)
    code_until = models.DateTimeField(null=True)

    state = models.CharField(max_length=5, choices=State.choices, default=State.OFF)
    error = models.CharField(max_length=300, blank=True)
    state_at = models.DateTimeField(default=timezone.now)
    # Lúc bấm Chép ngay.
    asked_at = models.DateTimeField(null=True)
    last_ok = models.DateTimeField("chép xong lúc", null=True)
    told_at = models.DateTimeField(null=True)

    class Meta:
        verbose_name = "nơi chép ra ngoài"
        verbose_name_plural = "nơi chép ra ngoài"

    def __str__(self):
        return self.get_kind_display()

    @classmethod
    def load(cls, kind):
        return cls.objects.get_or_create(kind=kind)[0]

    @property
    def secret_path(self):
        """Mật khẩu SFTP, Client secret. Trang web ghi, chỉ container của nơi này đọc được."""
        return f"he-thong/chep-{self.kind}"

    @property
    def can_retry(self):
        """Google chưa cho phép lần nào thì phải xin mã mới, việc đó đòi xác minh lại."""
        return self.kind == self.Kind.NAS or self.linked_at is not None

    @property
    def is_waiting(self):
        return self.state == self.State.TRY and timezone.now() - self.state_at <= self.LATE

    @property
    def is_late(self):
        return self.state == self.State.TRY and not self.is_waiting

    @property
    def is_old(self):
        good = self.state == self.State.GOOD and self.last_ok
        return bool(good) and timezone.now() - self.last_ok > self.OLD

    def move(self, state, error="", **more):
        """Đổi trạng thái, chỉ ghi các cột của container, không đụng tới khai báo."""
        self.put(state=state, error=error[:300], state_at=timezone.now(), **more)

    def put(self, **values):
        type(self).objects.filter(pk=self.pk).update(**values)
        for name, value in values.items():
            setattr(self, name, value)


class Trip(models.Model):
    """Một lần chép ra ngoài."""

    KEEP = timedelta(days=90)

    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name="trips")
    started_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True)
    files = models.PositiveIntegerField("số file", default=0)
    size = models.BigIntegerField("dung lượng", default=0)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "lần chép ra ngoài"
        verbose_name_plural = "lần chép ra ngoài"
        ordering = ["-id"]

    def __str__(self):
        return f"chép ra {self.place} lúc {timezone.localtime(self.started_at):%H:%M %d/%m/%Y}"


def warning():
    """Một câu cho trang Backup thiết bị khi bản nằm ngoài EveSystem chưa ổn."""
    setup = Rescue.load()
    if not setup.password_at:
        return "Chưa có bản cứu hộ. EveSystem hỏng thì chưa có chỗ khác để lấy cấu hình."
    if setup.error:
        return setup.error + "."
    rows = list(Place.objects.filter(is_on=True))
    if not rows:
        return "Bản cứu hộ mới chỉ nằm trên máy này. Chép thêm ra Synology hoặc Google Drive."
    for place in rows:
        if place.state in (Place.State.BAD, Place.State.KEY, Place.State.CODE):
            return f"{place}: {place.get_state_display().lower()}."
        if place.is_old:
            return f"{place}: hơn một ngày chưa chép được."
    return ""
