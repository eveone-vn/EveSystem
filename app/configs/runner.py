"""Nhận yêu cầu, đọc thiết bị, cất bản cấu hình. Chỉ container doc-cau-hinh chạy phần này.

Trang web chỉ gọi ask() để ghi yêu cầu, xem kết quả trong ConfigRun.
"""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from connect.models import PROOF_NAMES, DeviceAccount, HostKey
from connect.ssh import HostKeyChanged, SshProblem
from hardening.check import check
from ipam import arp
from vault.client import SecretLost, VaultProblem
from vault.signals import host_key_changed

from . import compare, devices, files
from .models import ConfigCopy, ConfigRun, ConfigText
from .signals import config_failed

log = logging.getLogger("eve.configs")
TICK = timedelta(seconds=3)
NIGHT = time(2, 10)
RETRY = timedelta(minutes=30)
WORKERS = 4
What, Why, Result = ConfigRun.What, ConfigRun.Why, ConfigRun.Result


def accounts():
    """Tài khoản đọc đã khai báo đủ để tự đọc cấu hình."""
    rows = DeviceAccount.objects.filter(
        purpose=DeviceAccount.Purpose.READ, device__is_active=True, device__mgmt_ip__isnull=False
    )
    return rows.exclude(platform="").select_related("device")


def ask(device, why, *, what=What.CONFIG, user=None, change=None):
    """Bấm nhiều lần thì dùng chung yêu cầu đang chờ, trừ yêu cầu của phiếu thay đổi."""
    if change is None:
        waiting = ConfigRun.objects.waiting().filter(device=device, what=what, change=None)
        if (run := waiting.first()) and not run.is_late:
            return run
    return ConfigRun.objects.create(device=device, why=why, what=what, asked_by=user, change=change)


def plan_night(now=None):
    """Mỗi đêm một lần. Lỗi thì sau 30 phút thử thêm một lần rồi mới báo."""
    now = now or timezone.now()
    today = timezone.localtime(now).date()
    start = timezone.make_aware(datetime.combine(today, NIGHT))
    if now < start:
        return
    for account in accounts():
        wanted = [What.CONFIG, What.ARP] if account.reads_arp else [What.CONFIG]
        for what in wanted:
            runs = list(
                account.device.config_runs.filter(what=what, why=Why.NIGHT, asked_at__gte=start)
            )
            again = (
                len(runs) == 1 and runs[0].result == Result.ERROR and now - runs[0].done_at >= RETRY
            )
            if not runs or again:
                ConfigRun.objects.create(
                    device=account.device, what=what, why=Why.NIGHT, asked_at=now
                )


def target_of(account, *, platform="", secret=None):
    """secret: hàm lấy từng phần bí mật, mặc định đọc thẳng trong kho."""
    device, secret = account.device, secret or account.secret
    by_ssh = account.protocol == DeviceAccount.Protocol.SSH
    key = HostKey.objects.filter(device=device, port=account.port).first()
    if by_ssh and key is None:
        raise SshProblem(
            "Chưa xác nhận khoá máy chủ SSH. Bấm Mở SSH một lần rồi xác nhận dấu vân tay"
        )
    Kind = DeviceAccount.Kind
    if account.kind == Kind.ASK:
        raise SshProblem("Tài khoản này phải lưu mật khẩu thì EveSystem mới tự đăng nhập được")
    try:
        return devices.Target(
            name=device.name,
            platform=platform or account.platform,
            address=device.mgmt_ip,
            port=account.port,
            username=account.username,
            known=(key.kind, key.fingerprint) if by_ssh else None,
            mark=account.mark,
            old_crypto=account.old_crypto,
            files=account.files.split(),
            password=secret("password") if account.kind == Kind.PASSWORD else None,
            key=secret("key") if account.kind == Kind.KEY else None,
            enable=secret("enable") if account.has_enable else "",
        )
    except SecretLost:
        DeviceAccount.objects.filter(pk=account.pk).update(is_lost=True)
        raise SshProblem("Mật khẩu trong kho không đọc được, nhập lại mật khẩu") from None


def _find_change(device, since, now):
    """Phiếu đang làm, hoặc đã làm xong trong khoảng giữa hai lần đọc."""
    from changes.models import Change

    during = Change.objects.filter(devices=device, started_at__lte=now)
    return during.filter(Q(finished_at=None) | Q(finished_at__gte=since)).first()


@transaction.atomic
def keep(device, data, *, platform="", is_text=True, file_name="", note="", change=None, now=None):
    """Cất một bản. Giống bản mới nhất thì chỉ dời mốc còn đúng. Trả về (bản, có phải bản mới)."""
    now = now or timezone.now()
    type(device).objects.select_for_update().get(pk=device.pk)
    text = devices.comparable(platform, data.decode("utf-8", "replace")) if is_text else ""
    digest = files.digest(text.encode() if is_text else data)
    last = device.configs.first()
    if last and last.digest == digest:
        last.last_seen = now
        # Lần đọc mỗi đêm có thể đã gặp thay đổi này trước khi phiếu bấm làm xong.
        if change and last.needs_look and last.taken_at >= change.started_at:
            last.change = change
        last.save(update_fields=["last_seen", "change"])
        _share(last, text)
        return last, False
    copy = ConfigCopy(
        device=device,
        platform=platform,
        is_text=is_text,
        file_name=file_name,
        note=note,
        taken_at=now,
        last_seen=now,
        digest=digest,
        size=len(data),
        is_first=last is None,
        change=change or (_find_change(device, last.last_seen, now) if last else None),
    )
    if last and last.is_text and is_text:
        try:
            before = devices.comparable(last.platform, files.read(last).decode("utf-8", "replace"))
        except files.FileBroken:
            log.error("Không đọc được bản cấu hình trước của thiết bị số %s", device.pk)
        else:
            if not compare.is_too_big(before, text):
                copy.added, copy.removed, copy.secrets = compare.count(before, text)
    files.write(copy, data)
    copy.save()
    _share(copy, text)
    return copy, True


def _share(copy, text):
    """Cập nhật bản đã ẩn bí mật cho Second Brain. File nhị phân thì không có gì để tìm."""
    if not copy.is_text:
        ConfigText.objects.filter(device=copy.device).delete()
        return
    if ConfigText.objects.filter(device=copy.device, copy=copy).exists():
        return
    # Cắt ở cuối dòng: cắt giữa một bí mật thì nửa đầu có thể không còn nhận ra được.
    kept = text if len(text) <= ConfigText.MOST else text[: ConfigText.MOST].rpartition("\n")[0]
    ConfigText.objects.update_or_create(
        device=copy.device,
        defaults={
            "copy": copy,
            "text": "\n".join(compare.masked_lines(kept)),
            "is_cut": len(kept) < len(text),
        },
    )


def _read(run_what, target):
    """Chạy ở luồng riêng, không đụng cơ sở dữ liệu."""
    if run_what == What.ARP:
        return devices.read_arp(target)
    return devices.read_config(target)


def _finish(run, account, found, now=None):
    if run.what == What.ARP:
        arp.save_seen(run.device, found, now)
        run.result = Result.SAME
        return
    # Bản lấy trước khi làm mà khác bản cũ thì thay đổi đó không phải của phiếu này.
    change = run.change if run.why == Why.AFTER else None
    copy, is_new = keep(
        run.device, found.encode(), platform=account.platform, change=change, now=now
    )
    run.copy, run.result = copy, Result.NEW if is_new else Result.SAME
    check(run.device, account.platform, found, now)


def _fail(run, problem):
    run.result, run.error = Result.ERROR, str(problem)[:300]
    if isinstance(problem, HostKeyChanged):
        # Máy chủ có thể có thêm chứng chỉ RDP, không đụng tới.
        keys = HostKey.objects.filter(device=run.device, protocol=DeviceAccount.Protocol.SSH)
        keys.update(refused=problem.fingerprint, refused_at=timezone.now())
        name = PROOF_NAMES[DeviceAccount.Protocol.SSH]
        host_key_changed.send(sender=HostKey, device=run.device, name=name)


def _close(run):
    run.done_at = timezone.now()
    run.save()
    if run.result != Result.ERROR or run.why != Why.NIGHT:
        return
    tried = run.device.config_runs.filter(
        what=run.what, why=Why.NIGHT, result=Result.ERROR, asked_at__gte=run.asked_at - 2 * RETRY
    )
    if tried.count() >= 2:
        config_failed.send(sender=ConfigRun, run=run)


def work(pool):
    """Làm hết các yêu cầu đang chờ, mỗi thiết bị một luồng."""
    ready = {account.device_id: account for account in accounts()}
    waiting, going = ConfigRun.objects.waiting().order_by("id").select_related("device"), {}
    for run in waiting:
        try:
            if (account := ready.get(run.device_id)) is None:
                raise SshProblem("Thiết bị chưa có tài khoản đọc cấu hình, hoặc thiếu IP quản trị")
            going[pool.submit(_read, run.what, target_of(account))] = run, account
        except SshProblem as problem:
            _fail(run, problem)
            _close(run)
    for job in as_completed(going):
        run, account = going[job]
        try:
            _finish(run, account, job.result())
        except (SshProblem, VaultProblem) as problem:
            _fail(run, problem)
        except Exception as error:
            # Một thiết bị trả lời lạ không được làm dừng các thiết bị khác.
            log.exception("Lỗi khi cất cấu hình thiết bị số %s", run.device_id)
            _fail(run, f"Lỗi trong EveSystem ({type(error).__name__}), xem nhật ký doc-cau-hinh")
        _close(run)


def drop_old(now=None):
    """Giữ 1 năm. Bản mới nhất của mỗi thiết bị thì luôn giữ, dù cũ tới đâu."""
    now = now or timezone.now()
    old = ConfigCopy.objects.filter(last_seen__lt=now - ConfigCopy.KEEP)
    for copy in old:
        if copy.device.configs.first() != copy:
            files.remove(copy)
            copy.delete()
    ConfigRun.objects.filter(done_at__lt=now - ConfigCopy.KEEP).delete()


class Reader:
    """Vòng lặp của container doc-cau-hinh."""

    CLEAN = timedelta(hours=12)

    def __init__(self):
        self.pool = ThreadPoolExecutor(WORKERS)
        self.cleaned_at = None

    def tick(self):
        now = timezone.now()
        plan_night(now)
        work(self.pool)
        if self.cleaned_at is None or now - self.cleaned_at > self.CLEAN:
            drop_old(now)
            self.cleaned_at = now
