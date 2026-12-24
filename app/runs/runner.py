"""Bộ chạy lệnh: nơi duy nhất gửi lệnh theo kịch bản tới thiết bị, chạy trong container chay-lenh.

Trang web chỉ ghi yêu cầu. Ở đây kiểm tra lại từ đầu: chữ ký, quyền, mã băm của kịch bản, từng dòng
lệnh, hãng. Không dựa vào việc trang web đã kiểm tra.
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.db import connection
from django.utils import timezone

from audit.log import record
from audit.models import AuditEvent
from configs.models import ConfigRun
from configs.runner import ask, target_of
from connect.models import DeviceAccount, HostKey
from connect.ssh import HostKeyChanged, SshProblem
from directory import ask as shelf
from directory import queue as directory
from directory.checks import login
from masking.secrets import redact
from playbooks.rules import Level, Platform
from rollback.models import Rollback
from vault.client import SecretLost, VaultProblem

from . import device, grants, plan, ports
from .models import Brake, Event, Grant, Run, Target

log = logging.getLogger("eve.runs")
TICK = timedelta(seconds=1)
# Không xác nhận được với cơ sở dữ liệu lâu hơn mức này thì tự dừng, vì có thể anh đã bấm dừng.
SILENT = 4
WORKERS = 5
COPY_WAIT = 5 * 60
# Lệnh cắt mất đường vào thì MikroTik đợi kết nối cũ hết hạn mới tự về, đo được 16 phút.
LOOK_AGAIN, LOOK_EVERY = timedelta(minutes=40), timedelta(minutes=3)
INTERRUPTED = "Bộ chạy lệnh bị ngắt giữa chừng"
Purpose, Kind, State = DeviceAccount.Purpose, Event.Kind, Target.State


class Stopped(Exception):
    pass


class Refused(Exception):
    """Lần chạy không được phép, chưa gửi gì."""


class Leash:
    """Dây dừng của một lần chạy. Vòng lặp chính nới mỗi giây, hết nới là không gửi lệnh nữa."""

    def __init__(self):
        self.link, self.is_cut = None, threading.Event()
        self.loosen()

    def loosen(self):
        self.seen = time.monotonic()

    def cut(self):
        self.is_cut.set()
        if self.link:
            # Đang chờ thiết bị trả lời thì kết nối đóng lại là thoát ra ngay.
            self.link.close()

    def check(self):
        if self.is_cut.is_set():
            raise Stopped("Đã bấm dừng")
        if time.monotonic() - self.seen > SILENT:
            raise Stopped("Mất liên lạc với cơ sở dữ liệu")


def refusal(run, now=None):
    """Vì sao lần chạy này không được phép. Chuỗi rỗng là được."""
    now = now or timezone.now()
    targets = list(run.targets.filter(state=State.WAITING).select_related("device"))
    if now - run.asked_at > Run.START_WITHIN:
        return "Để quá lâu chưa chạy, duyệt lại"
    if run.kind == Run.Kind.PLAY and (problem := run.version.refusal()):
        return problem
    if run.digest != run.version.digest or (
        run.level != (Level.CHANGE if run.kind == Run.Kind.UNDO else run.version.level)
    ):
        return "Kịch bản khác với lúc duyệt"
    if run.is_change and not run.is_signed:
        return "Lần chạy này không có chữ ký duyệt hợp lệ"
    if not targets:
        return "Chưa chọn thiết bị nào"
    devices = [target.device for target in targets]
    if problem := right(run, devices, now):
        return problem
    if run.is_change and run.kind == Run.Kind.PLAY and not _is_change_ready(run.change, devices):
        return "Phiếu thay đổi không ở bước Thực hiện, hoặc thiếu thiết bị"
    allowed = {
        choice.device.pk: choice
        for choice in plan.choices(
            {target.platform for target in targets},
            run.level,
            verify=True,
            only=[target.device_id for target in targets],
        )
    }
    for target in targets:
        choice = allowed.get(target.device_id)
        if choice is None or choice.platform != target.platform:
            return f"{target.device} không còn đúng loại thiết bị lúc duyệt"
        if choice.refusal:
            return f"{target.device}: {choice.refusal}"
        if problem := plan.wrong_lines(run, target):
            return f"{target.device}: {problem}"
        if run.kind == Run.Kind.PLAY and (problem := ports.refusal(target.device, target.lines)):
            return f"{target.device}: {problem}"
    return ""


def right(run, devices, now=None):
    """Lần chạy này dựa vào quyền đang mở hoặc lịch đang bật. Trả về vì sao không được."""
    if run.schedule_id is None:
        grant = Grant.objects.filter(pk=run.grant_id).first()
        if problem := grants.refusal(grant, devices, run.level, now):
            return problem
        return "" if run.user_id == grant.user_id else "Quyền này cấp cho người khác"
    schedule = run.schedule
    if run.level != Level.READ:
        return "Lịch chỉ chạy được kịch bản chỉ đọc"
    if not schedule.is_on or schedule.playbook_id != run.version.playbook_id:
        return "Lịch này đã tắt hoặc đã đổi kịch bản"
    allowed = set(schedule.devices.values_list("pk", flat=True))
    if not {device.pk for device in devices} <= allowed:
        return "Có thiết bị nằm ngoài lịch"
    return ""


def _is_change_ready(change, devices):
    if change is None or not change.started_at or change.finished_at:
        return False
    return {d.pk for d in devices} <= set(change.devices.values_list("pk", flat=True))


class Work:
    """Một lần chạy, làm trong luồng riêng."""

    def __init__(self, run, leash):
        self.run, self.leash = run, leash
        self.passwords = None

    def go(self):
        run = self.run
        try:
            state, note = self._all_targets()
        except Refused as problem:
            state, note = Run.State.FAILED, str(problem)
        except Stopped as problem:
            state, note = Run.State.STOPPED, str(problem)
        except Exception as error:
            log.exception("Lỗi khi chạy %s", run.pk)
            state = Run.State.FAILED
            note = f"Lỗi trong EveSystem ({type(error).__name__}), xem nhật ký chay-lenh"
        close(run, state, note)

    def _all_targets(self):
        targets = list(self.run.targets.filter(state=State.WAITING).select_related("device"))
        good, total = 0, self.run.targets.count()
        for target in targets:
            self.leash.check()
            # Quyền có thể vừa hết trong lúc làm thiết bị trước.
            if problem := right(self.run, [target.device]):
                raise Refused(problem)
            state = self._one(target)
            good += state == State.DONE
            if self.run.is_change and state != State.DONE:
                break
        self.leash.check()
        done, note = good == total, f"Đạt {good} trên {total} thiết bị"
        return (Run.State.DONE if done else Run.State.FAILED), note

    def _one(self, target):
        move(target, state=State.RUNNING, started_at=timezone.now())
        work = self._change if self.run.is_change else self._read
        try:
            state, note = work(target)
        except (SshProblem, VaultProblem) as problem:
            self._note_key(target, problem)
            state, note = State.FAILED, str(problem)
        except Exception as problem:
            # Dừng lúc còn đang sao lưu, đăng nhập thì chưa ai ghi kết luận cho thiết bị này.
            if target.state == State.RUNNING:
                note = str(problem) if isinstance(problem, Stopped) else "Lỗi trong EveSystem"
                note = f"{note}. Chưa gửi lệnh thay đổi nào" if self.run.is_change else note
                move(target, state=State.FAILED, note=note[:300], ended_at=timezone.now())
            raise
        move(target, state=state, note=note[:300], ended_at=timezone.now())
        return state

    def _note_key(self, target, problem):
        if isinstance(problem, HostKeyChanged):
            keys = HostKey.objects.filter(device=target.device, protocol="ssh")
            keys.update(refused=problem.fingerprint, refused_at=timezone.now())

    def _login_ad(self, target):
        """Mật khẩu nhập cho đúng lần chạy này, lấy ra là ngăn chứa nó mất luôn."""
        if self.passwords is None:
            try:
                self.passwords = shelf.take_out(self.run.token, self.run.pk)
            except SecretLost:
                raise SshProblem("Mật khẩu tạm đã hết hạn, duyệt chạy lại") from None
            finally:
                Run.objects.filter(pk=self.run.pk).update(token="")
        dc = target.device.controller
        names = ("port", "mark", "read_user", "read_point", "unlock_user", "unlock_point")
        settings = {name: getattr(dc, name) for name in names}
        settings["address"] = target.device.mgmt_ip
        return login(settings, self.passwords, "unlock" if self.run.is_change else "read")

    def _login(self, target):
        if target.platform == Platform.AD:
            return self._login_ad(target)
        accounts = {a.purpose: a for a in target.device.accounts.select_related("device")}
        reading = accounts[Purpose.READ]
        if not self.run.is_change:
            return target_of(reading)
        admin, grant = accounts[Purpose.ADMIN], self.run.grant
        if admin.changed_at > grant.starts_at:
            raise SshProblem("Mật khẩu quản trị vừa đổi sau khi cấp quyền, cấp quyền lại")
        try:
            return target_of(
                admin, platform=reading.platform, secret=grants.secret_from(grant, admin)
            )
        except SshProblem:
            # target_of không phân biệt được mất mật khẩu trong kho với phiếu đã huỷ.
            raise SshProblem(
                "Không lấy được mật khẩu quản trị, quyền có thể vừa bị thu hồi"
            ) from None

    def _open(self, target):
        login = self._login(target)
        self.leash.check()
        try:
            link = device.open_link(target.platform, login, self.run.is_change)
        except device.PROBLEMS as error:
            raise SshProblem(f"Không mở được dòng lệnh ({type(error).__name__})") from None
        self.leash.link = link
        return link

    def _send(self, target, link, step, line, is_undo=False):
        """Gửi một bước. Ghi lệnh trước khi gửi, ghi kết quả ngay khi thiết bị trả lời."""
        command = line["undo"] if is_undo else line["command"]
        log_row = {"target": target, "step": step, "is_undo": is_undo}
        self.leash.check()
        Event.objects.create(kind=Kind.SENT, command=command, **log_row)
        try:
            self.leash.check()
            reply = link.send(command, line["level"] == Level.CHANGE)
        except device.PROBLEMS as error:
            self.leash.check()
            text = f"Mất kết nối khi chờ thiết bị trả lời ({type(error).__name__})"
            Event.objects.create(kind=Kind.NOTE, text=text, **log_row)
            raise SshProblem(text) from None
        # Dừng làm đứt kết nối, câu trả lời cụt không dùng để kết luận được.
        self.leash.check()
        is_good = reply.is_ok if is_undo else reply.fits(line)
        text = redact(reply.text[: device.MAX_TEXT])
        Event.objects.create(kind=Kind.OK if is_good else Kind.BAD, text=text.strip(), **log_row)
        return is_good

    def _read(self, target):
        """Bước đọc nào lỗi thì vẫn chạy tiếp, chẩn đoán cần đủ thông tin."""
        link = self._open(target)
        try:
            bad = [
                step + 1
                for step, line in enumerate(target.lines)
                if not self._send(target, link, step, line)
            ]
        finally:
            link.close()
        if bad:
            return State.FAILED, f"Bước {', '.join(map(str, bad))} không đạt"
        return State.DONE, ""

    def _change(self, target):
        if target.platform != Platform.AD:  # mở khoá người dùng không đổi cấu hình nào
            before, problem = self._copy(target, ConfigRun.Why.BEFORE)
            if before is None:
                return State.SKIPPED, f"Không sao lưu được nên không chạy: {problem}"
            move(target, before=before)
        link, reason, is_stopped = self._open(target), "", False
        # MikroTik tự về như cũ khi kết nối đóng lại mà chưa xác nhận giữ.
        is_back = link.undoes_itself
        try:
            for step, line in enumerate(target.lines):
                if not self._send(target, link, step, line):
                    reason = f"Bước {step + 1} không đạt"
                    break
            else:
                self._keep(target, link)
        except Stopped as stop:
            reason, is_stopped = str(stop), True
        except SshProblem as lost:
            reason = str(lost)
        except Exception as error:
            # Đã gửi lệnh rồi thì dù lỗi gì cũng phải đưa thiết bị về, không bỏ ngang.
            log.exception("Lỗi khi chạy trên thiết bị số %s", target.device_id)
            reason = f"Lỗi trong EveSystem ({type(error).__name__})"
        try:
            if reason and not is_stopped and not link.undoes_itself:
                is_back = self._undo(target, link)
        finally:
            link.close()
        state, note = settle(target, reason, is_back, self._copy)
        if is_stopped:
            move(target, state=state, note=note[:300], ended_at=timezone.now())
            raise Stopped(reason)
        return state, note

    def _keep(self, target, link):
        self.leash.check()
        try:
            link.keep()
        except device.PROBLEMS as error:
            raise SshProblem(
                f"Không mở được kết nối mới để xác nhận ({type(error).__name__})"
            ) from None

    def _undo(self, target, link):
        """Chạy lệnh hoàn tác của các bước đã làm. True là mọi bước đều về như cũ."""
        for step in range(len(target.lines) - 1, -1, -1):
            line = target.lines[step]
            sent = target.events.filter(step=step, is_undo=False).values_list("kind", flat=True)
            if line["level"] != Level.CHANGE or Kind.SENT not in sent:
                continue
            if Kind.BAD in sent and "\n" not in line["command"]:
                continue
            if not line["undo"]:
                return False
            try:
                if not self._send(target, link, step, line, is_undo=True):
                    return False
            except (SshProblem, Stopped):
                return False
        return True

    def _copy(self, target, why):
        copy, problem = self.read_again(target, why)
        good = "Sao lưu cấu hình trước khi chạy" if why == "truoc" else "Đọc lại cấu hình"
        Event.objects.create(target=target, kind=Kind.NOTE, text=problem or good)
        return copy, problem

    def read_again(self, target, why=ConfigRun.Why.AFTER):
        """Nhờ container doc-cau-hinh lấy cấu hình. Trả về (bản cấu hình, lý do lỗi)."""
        job = ask(target.device, why, user=self.run.user, change=self.run.change)
        until = time.monotonic() + COPY_WAIT
        while job.done_at is None and time.monotonic() < until:
            if why == ConfigRun.Why.BEFORE:
                self.leash.check()
            time.sleep(0.5)
            job = ConfigRun.objects.select_related("copy").get(pk=job.pk)
        if not job.done_at:
            return None, "bộ đọc cấu hình không trả lời"
        return (job.copy, "") if job.is_good else (None, job.error)


def settle(target, reason, is_back, copy):
    """Kết luận sau khi đóng kết nối. Chỉ ghi đã về như cũ khi cấu hình đọc lại trùng bản trước."""
    changed = plan.undo_lines(target) or any(
        target.lines[step]["level"] == Level.CHANGE
        for step in target.events.filter(kind=Kind.SENT).values_list("step", flat=True)
    )
    if reason and not changed:
        return State.FAILED, f"{reason}. Chưa gửi lệnh thay đổi nào"
    if target.platform == Platform.AD:
        if reason and is_back:
            return State.FAILED, f"{reason}. DC chưa đổi gì"
        if reason:
            return State.LEFT, f"{reason}. Mở tài khoản này trên DC để xem lại"
        return State.DONE, ""
    after, problem = copy(target, ConfigRun.Why.AFTER)
    move(target, after=after)
    if not reason:
        if after is None:
            return State.DONE, f"Chưa đọc lại được cấu hình: {problem}"
        old = target.run.undo_of
        is_same = old and _same(after, old.before)
        return State.DONE, "Cấu hình đọc lại trùng bản trước khi chạy" if is_same else ""
    if is_back and _same(after, target.before):
        return State.BACK, f"{reason}. Cấu hình đọc lại trùng bản sao lưu trước khi chạy"
    if after is None:
        wait = (
            ". MikroTik sẽ tự về trong khoảng 20 phút, EveSystem kiểm lại mỗi 3 phút"
            if is_back
            else ""
        )
        return State.LEFT, f"{reason}. Chưa đọc lại được cấu hình: {problem}{wait}"
    return State.LEFT, f"{reason}. Xem lại thiết bị, lệnh hoàn tác soạn sẵn ở dưới"


def _same(one, other):
    """Về như cũ thì EveSystem vẫn cất thành bản mới, nên so nội dung, không so bản."""
    return bool(one and other) and one.digest == other.digest


def move(target, **values):
    """Chỉ ghi các cột trạng thái, tài khoản của container này không sửa được cột khác."""
    for name, value in values.items():
        setattr(target, name, value)
    Target.objects.filter(pk=target.pk).update(**values)


def close(run, state, note):
    now = timezone.now()
    run.targets.filter(state=State.WAITING).update(state=State.SKIPPED, ended_at=now)
    row = Run.objects.filter(pk=run.pk)
    row.update(state=state, note=note[:300], ended_at=now, token="")
    word = Run.State(state).label.lower()
    record(AuditEvent.Action.RUN, f"{run}: {word}. {note}", obj=run, actor=run.user)


class Runner:
    """Vòng lặp của container chay-lenh."""

    def __init__(self, pool=None):
        self.pool = pool or ThreadPoolExecutor(WORKERS + 3)
        self.live, self.sweeping, self.looking, self.checking = {}, None, None, None
        self.look_at = timezone.now()

    @staticmethod
    def _is_changing():
        """Đang có thiết bị được hoàn tác, khôi phục."""
        return Rollback.objects.filter(state=Rollback.State.RUNNING).exists()

    def tick(self):
        self._close_leftovers()
        self._hold()
        if self.sweeping is None or self.sweeping.done():
            self.sweeping = self.pool.submit(self._apart, self._sweep)
        if timezone.now() >= self.look_at and (self.looking is None or self.looking.done()):
            self.look_at = timezone.now() + LOOK_EVERY
            self.looking = self.pool.submit(self._apart, self._look_again)
        if self.checking is None or self.checking.done():
            self.checking = self.pool.submit(self._apart, directory.run_next)
        self._start()

    def _hold(self):
        """Nới dây cho lần chạy còn được phép, cắt dây của lần chạy bị bấm dừng."""
        rows = Run.objects.filter(pk__in=list(self.live))
        stopped = set(rows.filter(stop_asked=True).values_list("pk", flat=True))
        for pk, leash in list(self.live.items()):
            if pk in stopped:
                leash.cut()
            else:
                leash.loosen()

    def _start(self):
        pulled = Brake.load().pulled_at
        if pulled is None:
            plan.run_schedules()
        waiting = Run.objects.filter(state=Run.State.WAITING).order_by("asked_at")
        busy = Run.objects.filter(pk__in=list(self.live), level=Level.CHANGE).exists()
        busy = busy or self._is_changing()
        for run in waiting.select_related(
            "version__playbook", "grant", "user", "undo_of", "change", "schedule"
        ):
            if run.stop_asked or (pulled and run.asked_at <= pulled):
                close(run, Run.State.STOPPED, "Đã bấm dừng")
                continue
            # Mỗi lúc một lần chạy có thay đổi, chồng nhau thì không biết cái nào gây lỗi.
            if len(self.live) >= WORKERS or (run.is_change and busy):
                continue
            if problem := self._refusal(run):
                close(run, Run.State.FAILED, problem)
                record(AuditEvent.Action.BLOCKED, f"Không chạy {run}: {problem}", obj=run)
                continue
            busy = busy or run.is_change
            Run.objects.filter(pk=run.pk).update(state=Run.State.RUNNING, started_at=timezone.now())
            self.live[run.pk] = leash = Leash()
            self.pool.submit(self._apart, self._work, run, leash)

    def _refusal(self, run):
        try:
            return refusal(run)
        except (SecretLost, VaultProblem):
            return "Chưa đọc được khoá đối chiếu chữ ký trong kho mật khẩu"

    def _work(self, run, leash):
        try:
            Work(run, leash).go()
        finally:
            self.live.pop(run.pk, None)

    def _sweep(self):
        try:
            grants.sweep()
        except (SecretLost, VaultProblem) as problem:
            log.warning("Chưa thu hồi được quyền trong kho: %s", type(problem).__name__)

    def _look_again(self):
        """Máy MikroTik còn thay đổi dở: đọc lại cấu hình cho tới khi thấy nó đã tự về như cũ."""
        since = timezone.now() - LOOK_AGAIN
        rows = Target.objects.filter(state=State.LEFT, platform="mikrotik", ended_at__gt=since)
        for target in rows.exclude(events__kind=Kind.BACK).select_related(
            "device", "before", "run"
        ):
            later = target.device.run_targets.filter(run__asked_at__gt=target.run.asked_at)
            if later.exists():
                continue
            copy, _ = Work(target.run, Leash()).read_again(target)
            if _same(copy, target.before):
                text = "Đọc lại cấu hình: trùng bản trước khi chạy, thiết bị đã tự về như cũ"
                Event.objects.create(target=target, kind=Kind.BACK, text=text)

    def _apart(self, job, *arguments):
        """Mỗi luồng có kết nối cơ sở dữ liệu riêng, xong thì trả lại."""
        try:
            job(*arguments)
        except Exception:
            log.exception("Lỗi trong bộ chạy lệnh")
        finally:
            if threading.current_thread() is not threading.main_thread():
                connection.close()

    def _close_leftovers(self):
        """Ghi là đang chạy mà không luồng nào chạy: bộ chạy lệnh vừa bị ngắt giữa chừng."""
        lost = Run.objects.filter(state=Run.State.RUNNING).exclude(pk__in=list(self.live))
        for run in lost.select_related("version", "user"):
            for target in run.targets.filter(state=State.RUNNING).select_related("device"):
                self.pool.submit(self._apart, self._settle_leftover, run, target)
            close(run, Run.State.STOPPED, INTERRUPTED)

    def _settle_leftover(self, run, target):
        if run.is_change and target.before_id:
            is_back = target.platform == "mikrotik"
            state, note = settle(target, INTERRUPTED, is_back, Work(run, Leash())._copy)
        else:
            state, note = State.FAILED, INTERRUPTED
        move(target, state=state, note=note[:300], ended_at=timezone.now())
