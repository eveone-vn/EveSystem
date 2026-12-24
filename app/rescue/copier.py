"""Chép bản cứu hộ, backup hằng ngày của EveSystem ra Synology, Google Drive.

Mỗi nơi một container: chep-nas chỉ ra mạng nội bộ, chep-drive chỉ ra Internet. Cả hai chỉ đọc
được nguồn, mỗi bên chỉ đọc được mật khẩu của mình.

Ở nơi chép có ba thư mục: cuu-ho là các file 7z, he-thong là kho backup của EveSystem, da-xoa giữ
30 ngày những file đã bị thay hoặc xoá ở nguồn, phòng khi nguồn hỏng.
"""

import base64
import hashlib
import json
import logging
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import paramiko
from django.conf import settings
from django.utils import timezone

from connect import ssh
from vault.client import VaultProblem, vault

from . import google
from .models import Archive, Place, Trip
from .rclone import SHORT, CopyProblem, call, obscure, pulse, there
from .signals import copy_failed

log = logging.getLogger("eve.rescue")
State = Place.State
RETRY = timedelta(minutes=30)
TELL = timedelta(hours=24)
KEPT_DAYS = 30
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
FOLDER_GOOGLE = "EveSystem"
KNOWN_HOSTS = Path("/tmp/may-chu-ssh")  # noqa: S108 (thư mục riêng của container)
TRIAL = "eve-thu-ghi.txt"
CHANGED = "Khoá máy chủ SSH đã đổi so với lần xác nhận trước, đã dừng chép"


class KeyProblem(CopyProblem):
    """Chưa xác nhận khoá máy chủ hoặc khoá đã đổi. place đã được ghi trạng thái."""


def repo_state():
    """(đang có lượt backup, lúc bắt đầu lượt gần nhất, lúc xong lượt gần nhất)."""
    try:
        data = json.loads((settings.BACKUP_STATE_DIR / "backup.json").read_text())
        return bool(data["running"]), int(data["last_run"]), int(data["last_success"])
    except (OSError, ValueError, KeyError, TypeError):
        return False, 0, 0


def key_fingerprint(text):
    """Dấu vân tay kiểu ssh-keygen -l, hiện cho người dùng so."""
    digest = hashlib.sha256(base64.b64decode(text)).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


class Nas:
    """Synology, nối bằng SFTP."""

    def __init__(self, place):
        self.place = place

    def _reach(self):
        """Nối, so khoá máy chủ. Chưa có hoặc khác thì dừng, chưa gửi mật khẩu."""
        place = self.place
        known = (place.key_kind, key_fingerprint(place.key_text)) if place.key_text else None
        try:
            try:
                transport = ssh.reach(place.host, place.port, known)
                if known:
                    return transport
            except ssh.HostKeyChanged:
                transport = ssh.reach(place.host, place.port)
        except ssh.SshProblem as problem:
            raise CopyProblem(str(problem).replace("Thiết bị", "Synology")) from None
        key = transport.get_remote_server_key()
        transport.close()
        error = CHANGED if known else ""
        place.move(State.KEY, error, new_kind=key.get_name(), new_key=key.get_base64())
        if known:
            copy_failed.send(sender=Place, place=place, error=error)
        raise KeyProblem(error or "Chờ xác nhận khoá máy chủ")

    def prepare(self):
        """Thử đăng nhập, thử ghi rồi xoá một file nhỏ."""
        place, password = self.place, vault().get(self.place.secret_path)
        if not password:
            raise CopyProblem("Mật khẩu không còn trong kho, nhập lại mật khẩu")
        transport = self._reach()
        try:
            try:
                ssh.login(transport, place.username, password=password)
            except ssh.SshProblem:
                raise CopyProblem("Synology không nhận tài khoản, mật khẩu này") from None
            try:
                box = paramiko.SFTPClient.from_transport(transport)
            except paramiko.SSHException:
                raise CopyProblem("Tài khoản này chưa được phép dùng SFTP") from None
            try:
                box.stat(place.folder)
            except OSError:
                raise CopyProblem("Không thấy thư mục đã khai trên Synology") from None
            path = f"{place.folder}/{TRIAL}"
            try:
                with box.open(path, "w") as file:
                    file.write("EveSystem thử quyền ghi, file này tự xoá.\n")
                box.remove(path)
            except OSError:
                raise CopyProblem("Tài khoản không ghi được vào thư mục này") from None
        except (paramiko.SSHException, EOFError, OSError):
            raise CopyProblem("Synology ngắt kết nối giữa chừng") from None
        finally:
            transport.close()
        return True

    def options(self):
        """Khai báo cho rclone. Nối thử trước để biết khoá máy chủ còn đúng không."""
        self._reach().close()
        place = self.place
        KNOWN_HOSTS.write_text(f"[{place.host}]:{place.port} {place.key_kind} {place.key_text}\n")
        if place.port == 22:
            KNOWN_HOSTS.write_text(f"{place.host} {place.key_kind} {place.key_text}\n")
        kinds = "rsa-sha2-512 rsa-sha2-256" if place.key_kind == "ssh-rsa" else place.key_kind
        return {
            "TYPE": "sftp",
            "HOST": place.host,
            "PORT": str(place.port),
            "USER": place.username,
            "PASS": obscure(vault().get(place.secret_path) or ""),
            "KNOWN_HOSTS_FILE": str(KNOWN_HOSTS),
            "HOST_KEY_ALGORITHMS": kinds,
            # Chỉ dùng SFTP, không gõ lệnh trên Synology.
            "SHELL_TYPE": "none",
            "DISABLE_HASHCHECK": "true",
        }

    @property
    def root(self):
        return self.place.folder

    def check(self, source, target, options, *, whole):
        """whole: đọc lại từng byte. Kho restic lớn nên chỉ so tên, dung lượng."""
        how = "--download" if whole else "--size-only"
        call(["check", source, target, "--one-way", how, *SKIP], options)

    def leave(self):
        pass


class Drive:
    """Google Drive, chỉ thấy file do chính EveSystem tạo."""

    TOKEN = "he-thong/ma-google"  # noqa: S105 (đường dẫn trong kho)
    root = FOLDER_GOOGLE

    def __init__(self, place):
        self.place, self.asking, self.poll_at = place, None, 0

    def _secret(self):
        if not (secret := vault().get(self.place.secret_path)):
            raise CopyProblem("Client secret không còn trong kho, nhập lại")
        return secret

    def prepare(self):
        """True là nối được. False là đang chờ nhập mã."""
        place = self.place
        if not place.linked_at:
            if place.state == State.CODE and self.asking:
                return self._poll()
            self.asking = google.ask(place.client_id)
            self.poll_at = time.monotonic() + self.asking.every
            place.move(
                State.CODE,
                code=self.asking.user_code,
                code_url=self.asking.url,
                code_until=self.asking.until,
            )
            return False
        call(["mkdir", there(self.root)], self.options(), SHORT)
        return True

    def _poll(self):
        if time.monotonic() < self.poll_at:
            return False
        self.poll_at = time.monotonic() + self.asking.every
        token = google.poll(self.asking, self.place.client_id, self._secret())
        if not token:
            return False
        vault().put(self.TOKEN, token)
        self.asking = None
        self.place.move(State.TRY, linked_at=timezone.now(), code="", code_until=None)
        call(["mkdir", there(self.root)], self.options(), SHORT)
        return True

    def options(self):
        if not (token := vault().get(self.TOKEN)):
            raise CopyProblem("Chưa kết nối Google, bấm Kết nối lại")
        return {
            "TYPE": "drive",
            "SCOPE": "drive.file",
            "CLIENT_ID": self.place.client_id,
            "CLIENT_SECRET": self._secret(),
            "TOKEN": token,
        }

    def check(self, source, target, options, *, whole):
        """Google lưu sẵn mã băm của từng file nên so được mà không phải tải về."""
        call(["check", source, target, "--one-way", *SKIP], options)

    def leave(self):
        """Đã ngắt kết nối trên trang web: huỷ mã ở Google, xoá trong kho."""
        self.asking = None
        if token := vault().get(self.TOKEN):
            google.revoke(token)
            vault().drop(self.TOKEN)


SIDES = {Place.Kind.NAS: Nas, Place.Kind.DRIVE: Drive}
# File đang ghi dở, khoá của restic.
SKIP = ["--exclude", "/locks/**", "--exclude", "*.tam"]


def _sources(place):
    """([(thư mục nguồn, tên ở nơi chép, có so từng byte không)], [nguồn nào đang hỏng]).

    Chép là làm cho nơi chép giống hệt nguồn, nguồn trống mà cứ chép thì xoá sạch bản đang giữ.
    Một nguồn hỏng thì bỏ qua nguồn đó, nguồn kia vẫn chép.
    """
    found, problems = [], []
    if Archive.objects.exists():
        if not any(Path(settings.RESCUE_ROOT).glob("*.7z")):
            problems.append("Thư mục bản cứu hộ trống trong khi phải có file, chưa chép bản cứu hộ")
        else:
            found.append((str(settings.RESCUE_ROOT), "cuu-ho", True))
    if place.has_repo:
        if not (settings.REPO_ROOT / "config").exists():
            problems.append("Không thấy kho backup hằng ngày, kiểm tra ổ chứa backup")
        else:
            found.append((str(settings.REPO_ROOT), "he-thong", False))
    if not found and not problems:
        problems.append("Chưa có gì để chép. Đặt mật khẩu bản cứu hộ trước")
    return found, problems


def _wait_for_repo():
    """Chờ lượt backup đang chạy xong. Trả về lúc bắt đầu của lượt gần nhất."""
    until = time.monotonic() + 3600
    while (state := repo_state())[0]:
        if time.monotonic() > until:
            raise CopyProblem("Backup hằng ngày chạy quá một giờ, lần sau chép tiếp")
        pulse()
        time.sleep(5)
    return state[1]


def _carry(side, place, trip):
    """Chép, so lại. Trong lúc chép mà restic ghi thêm thì chép lại một lượt nữa."""
    options, (sources, problems) = side.options(), _sources(place)
    day = f"{timezone.localdate():%Y-%m-%d}"
    for source, name, whole in sources:
        target = there(f"{side.root}/{name}")
        for _ in range(3):
            before = None if whole else _wait_for_repo()
            aside = there(f"{side.root}/da-xoa/{day}/{name}")
            done = call(["sync", source, target, "--backup-dir", aside, *SKIP], options)
            trip.files, trip.size = trip.files + done.files, trip.size + done.size
            if whole or repo_state()[:2] == (False, before):
                break
        else:
            raise CopyProblem("Backup hằng ngày chạy liên tục nên chưa chép trọn được")
        side.check(source, target, options, whole=whole)
    # Nguồn đang hỏng thì giữ nguyên mọi file cũ ở nơi chép, có thể phải dùng tới.
    if problems:
        raise CopyProblem(". ".join(problems))
    _forget_old(f"{side.root}/da-xoa", options)


def _forget_old(aside, options):
    """Bỏ các ngày cũ của phần đã thay, đã xoá.

    Xét theo tên thư mục là ngày bị thay. Ngày ghi trong file là ngày tạo ra nó, xét theo ngày đó
    thì file cũ vừa bị xoá nhầm sẽ mất luôn.
    """
    call(["mkdir", there(aside)], options, SHORT)
    oldest = f"{timezone.localdate() - timedelta(days=KEPT_DAYS):%Y-%m-%d}"
    for line in call(["lsf", "--dirs-only", there(aside)], options, SHORT).out.splitlines():
        day = line.strip("/")
        if DAY.fullmatch(day) and day < oldest:
            call(["purge", there(f"{aside}/{day}")], options, SHORT * 5)


def is_due(place, now):
    running, _, repo_ok = repo_state()
    if running and place.has_repo:
        return False
    last = place.trips.first()
    if last is None or (place.asked_at and place.asked_at > last.started_at):
        return True
    if last.error or not last.done_at:
        return now - last.started_at >= RETRY
    # Lần chép bắt đầu trong lúc đang đóng file thì chưa thấy file đó, phải chép thêm lần nữa.
    if Archive.objects.filter(done_at__gt=last.started_at).exists():
        return True
    return place.has_repo and repo_ok > last.started_at.timestamp()


class Copier:
    """Vòng lặp của một container chép."""

    CLEAN = timedelta(hours=12)

    def __init__(self, kind):
        self.kind, self.side = kind, None
        self.cleaned_at = datetime.min.replace(tzinfo=UTC)

    def tick(self):
        now, place = timezone.now(), Place.load(self.kind)
        if self.side is None:
            # Container vừa chạy lại: lần chép dở trước đó coi như lỗi, mã Google phải xin lại.
            place.trips.filter(done_at=None).update(done_at=now, error="Container dừng giữa chừng")
            self.side = SIDES[self.kind](place)
        self.side.place = place
        if not place.is_on:
            self._off(place)
        elif place.state in (State.TRY, State.CODE):
            self._prepare(place)
        elif place.state == State.GOOD and is_due(place, now):
            self._copy(place, now)
        if now - self.cleaned_at > self.CLEAN:
            place.trips.filter(started_at__lt=now - Trip.KEEP).delete()
            self.cleaned_at = now

    def _off(self, place):
        # Kho không trả lời thì trạng thái chưa đổi, lượt sau làm lại.
        if place.state != State.OFF:
            self.side.leave()
            place.move(State.OFF, linked_at=None, code="", code_until=None)

    def _prepare(self, place):
        try:
            if self.side.prepare():
                place.move(State.GOOD, asked_at=timezone.now())
        except KeyProblem:
            pass
        except (CopyProblem, VaultProblem) as problem:
            place.move(State.BAD, str(problem), code="", code_until=None)

    def _copy(self, place, now):
        trip, is_told = Trip.objects.create(place=place, started_at=now), False
        try:
            _carry(self.side, place, trip)
        except KeyProblem as problem:
            # Lúc thấy khoá đổi đã nhắn rồi.
            trip.error, is_told = str(problem)[:300], True
        except (CopyProblem, VaultProblem) as problem:
            trip.error = str(problem)[:300]
        except Exception as error:
            log.exception("Lỗi khi chép ra %s", place)
            trip.error = f"Lỗi trong EveSystem ({type(error).__name__}), xem nhật ký container"
        trip.done_at = timezone.now()
        trip.save()
        if not trip.error:
            place.put(last_ok=trip.done_at, told_at=None)
            return
        last = place.trips.values_list("error", flat=True)[:2]
        is_told = is_told or (place.told_at and now - place.told_at < TELL)
        if len(last) == 2 and all(last) and not is_told:
            place.put(told_at=now)
            copy_failed.send(sender=Place, place=place, error=trip.error)
