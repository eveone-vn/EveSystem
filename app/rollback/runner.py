"""Hoàn tác, khôi phục thiết bị. Chạy trong container chay-lenh, cùng vòng lặp với bộ chạy lệnh.

Lần nào cũng theo một khung: kiểm tra lại quyền, lấy bản backup, làm, lấy bản backup sau, so với
bản cần về. Chỉ báo đã về như cũ khi hai bản trùng nhau.
"""

import logging
import threading
import time

from django.db import connection
from django.utils import timezone

from audit.log import record
from audit.models import AuditEvent
from configs.models import ConfigRun
from configs.runner import target_of
from connect.models import DeviceAccount, HostKey
from connect.ssh import HostKeyChanged, SshProblem
from masking.secrets import redact
from playbooks.rules import Level, Platform
from runs import grants
from runs.models import Brake, Grant, Run
from runs.runner import INTERRUPTED, Leash, Stopped
from vault.client import SecretLost, VaultProblem

from . import device, pack, plan
from .models import Line, Rollback

log = logging.getLogger("eve.rollback")
Kind, State, Why = Line.Kind, Rollback.State, ConfigRun.Why
COPY_WAIT = 5 * 60
# Đợi thiết bị khởi động lại sau khi nạp file. Đo trên CHR khoảng 45 giây.
BOOT_WAIT, KNOCK_EVERY = 10 * 60, 5
RECONNECT = 90
MOST_STEPS = 200
# Đồng hồ, lúc ghi nhật ký lệch nhau vài giây.
SLACK = 15


class Failed(Exception):
    """Không làm được. is_touched: thiết bị có thể đã đổi."""

    def __init__(self, note, is_touched=False):
        super().__init__(note)
        self.is_touched = is_touched


def refusal(row, now=None):
    now = now or timezone.now()
    if now - row.asked_at > Rollback.START_WITHIN:
        return "Để quá lâu chưa làm, duyệt lại"
    if not row.is_signed:
        return "Lần này không có chữ ký duyệt hợp lệ"
    if row.user_id != row.grant.user_id:
        return "Quyền này cấp cho người khác"
    return grants.refusal(row.grant, [row.device], Level.CHANGE, now) or plan.refusal(
        row, verify=True
    )


def request_copy(row, why):
    """Luôn hỏi lần đọc mới, không dùng chung lần đang chờ vì lần đó có thể đọc trước khi sửa."""
    return ConfigRun.objects.create(device=row.device, why=why, asked_by=row.user)


class Work:
    def __init__(self, row, leash):
        self.row, self.leash, self.link = row, leash, None

    def go(self):
        row, is_undo = self.row, self.row.kind == Rollback.Kind.UNDO
        try:
            self._back_up()
            self.key = self._given(pack.KEY)
            if not is_undo:
                self._restore()
            elif row.platform == Platform.MIKROTIK:
                self._undo_steps()
            else:
                self._undo_commands()
            state, note = self._conclude()
        except Failed as problem:
            state, note = self._after_problem(str(problem), problem.is_touched)
        except (Stopped, SshProblem, VaultProblem) as problem:
            state, note = self._after_problem(str(problem), self.is_touched)
        except Exception as error:
            log.exception("Lỗi khi làm %s", row.pk)
            text = f"Lỗi trong EveSystem ({type(error).__name__}), xem nhật ký chay-lenh"
            state, note = self._after_problem(text, self.is_touched)
        finally:
            self._close_link()
        close(row, state, note)

    # Đã gửi lệnh làm đổi thiết bị chưa.
    is_touched = False

    def say(self, kind, text):
        Line.objects.create(rollback=self.row, kind=kind, text=redact(text))

    # ----- Backup trước, sau -----

    def _copy(self, why):
        row = self.row
        job = request_copy(row, why)
        until = time.monotonic() + COPY_WAIT
        while job.done_at is None and time.monotonic() < until:
            if why == Why.BEFORE:
                self.leash.check()
            time.sleep(0.5)
            job = ConfigRun.objects.select_related("copy").get(pk=job.pk)
        if job.done_at is None:
            return None, "bộ đọc cấu hình không trả lời"
        return (job.copy, "") if job.is_good else (None, job.error)

    def _back_up(self):
        row = self.row
        copy, problem = self._copy(Why.BEFORE)
        if copy is None:
            raise Failed(f"Không backup được nên không làm: {problem}")
        move(row, before=copy)
        self.say(Kind.OK, "Đã lấy bản backup trước khi làm")
        if row.kind == Rollback.Kind.UNDO and copy.digest != row.entry.after.digest:
            raise Failed("Thiết bị vừa được sửa tiếp, hoàn tác sẽ mất phần sửa sau")

    def _conclude(self):
        self._close_link()
        copy, problem = self._copy(Why.AFTER)
        move(self.row, after=copy)
        if copy is None:
            return State.LEFT, f"Đã làm xong nhưng chưa đọc lại được cấu hình: {problem}"
        if copy.digest == self.row.copy.digest:
            self.say(Kind.OK, "Đọc lại cấu hình: trùng bản cần về")
            return State.DONE, "Cấu hình đọc lại trùng bản cần về"
        self.say(Kind.BAD, "Đọc lại cấu hình: còn khác bản cần về")
        return State.LEFT, "Đã làm xong nhưng cấu hình còn khác bản cần về, mở So sánh để xem"

    def _after_problem(self, note, is_touched):
        self._close_link()
        if not is_touched:
            return State.KEPT, f"{note}. Thiết bị không bị thay đổi"
        copy, problem = self._copy(Why.AFTER)
        move(self.row, after=copy)
        if copy is None:
            return State.LEFT, f"{note}. Chưa đọc lại được cấu hình: {problem}"
        if copy.digest == self.row.copy.digest:
            return State.DONE, f"{note}. Cấu hình đọc lại vẫn trùng bản cần về"
        if self.row.before and copy.digest == self.row.before.digest:
            return State.KEPT, f"{note}. Thiết bị đang đúng như trước khi làm"
        return State.LEFT, f"{note}. Thiết bị có thể còn dở, mở So sánh để xem"

    # ----- Kết nối -----

    def _given(self, name):
        try:
            return grants.extra_from(self.row.grant, name)
        except SecretLost:
            raise Failed("Quyền vừa hết hoặc bị thu hồi, duyệt lại") from None

    def _login(self):
        row = self.row
        accounts = {a.purpose: a for a in row.device.accounts.select_related("device")}
        admin = accounts[DeviceAccount.Purpose.ADMIN]
        if admin.changed_at > row.grant.starts_at:
            raise SshProblem("Mật khẩu quản trị vừa đổi sau khi duyệt, duyệt lại")
        secret = grants.secret_from(row.grant, admin)
        try:
            return target_of(admin, platform=row.copy.platform, secret=secret)
        except SshProblem:
            raise SshProblem("Không lấy được mật khẩu quản trị, quyền có thể vừa hết") from None

    def _open(self, opener=None):
        self.leash.check()
        try:
            self.link = (opener or device.Mikrotik)(self.login)
        except HostKeyChanged as problem:
            keys = HostKey.objects.filter(device=self.row.device, protocol="ssh")
            keys.update(refused=problem.fingerprint, refused_at=timezone.now())
            raise
        except device.PROBLEMS as error:
            raise SshProblem(f"Không mở được dòng lệnh ({type(error).__name__})") from None
        self.leash.link = self.link
        return self.link

    def _close_link(self):
        if self.link:
            self.link.close()
        self.link = self.leash.link = None

    def _reopen(self, seconds, every):
        """Nối lại sau khi mất kết nối. Khoá máy chủ, mật khẩu sai thì báo ngay, không thử mãi."""
        self._close_link()
        until, problem = time.monotonic() + seconds, None
        while time.monotonic() < until:
            time.sleep(every)
            try:
                return self._open()
            except HostKeyChanged:
                raise
            except SshProblem as error:
                problem = error
        raise SshProblem(f"Không nối lại được thiết bị: {problem}")

    # ----- MikroTik: hoàn tác từng việc trong lịch sử -----

    def _undo_steps(self):
        row = self.row
        goal, start = self._given(pack.GOAL), self._given(pack.NOW)
        self.login = self._login()
        link = self._open()
        if self._mark() != start:
            raise Failed("Cấu hình đọc bằng tài khoản quản trị khác bản backup, không hoàn tác")
        steps = self._steps_of_entry(link.history())
        for count, step in enumerate(steps, 1):
            self.leash.check()
            self.say(Kind.SENT, f"Hoàn tác việc {count}: {step.action} (của {step.by})")
            self.is_touched = True
            if self._press(device.UNDO) == goal:
                self.say(Kind.OK, "Cấu hình đã trùng bản trước khi sửa")
                if left := steps[count:]:
                    names = ", ".join(step.action for step in left[:5])
                    self.say(Kind.NOTE, f"Không đụng tới việc cũ hơn cùng khoảng giờ: {names}")
                return
        self._redo_all(len(steps), start)
        raise Failed(
            f"Hoàn tác hết {len(steps)} việc vẫn chưa trùng bản trước, đã làm lại như cũ. "
            f"Dùng Khôi phục nguyên thiết bị cho bản {timezone.localtime(row.copy_taken_at):%H:%M}",
            is_touched=True,
        )

    def _steps_of_entry(self, history):
        """Các việc của đúng lần sửa này. Có việc mới hơn thì dừng, đó là việc của người khác."""
        entry, now = self.row.entry, timezone.now()
        newest = (now - entry.ended_at).total_seconds() - SLACK
        oldest = (now - entry.before.last_seen).total_seconds() + SLACK
        steps = []
        for step in history:
            if step.age is None or step.age > oldest:
                break
            if step.age < newest:
                raise Failed(
                    f"Sau lần sửa này còn việc không hiện trong file cấu hình: {step.action} "
                    f"(của {step.by}). Hoàn tác sẽ mất việc đó"
                )
            if not step.can_undo:
                break
            steps.append(step)
        if not steps:
            raise Failed(
                "Thiết bị không còn giữ lịch sử của lần sửa này, thường do đã khởi động lại. "
                "Dùng Khôi phục nguyên thiết bị"
            )
        return steps[:MOST_STEPS]

    def _mark(self):
        return pack.mark(self.key, self.row.copy.platform, self.link.text())

    def _press(self, command):
        """Gửi /undo hoặc /redo rồi đọc lại. Mất kết nối giữa chừng thì nối lại rồi đọc."""
        try:
            answer = self.link.run(command)
            if answer:
                self.say(Kind.BAD, answer)
                raise Failed("Thiết bị không nhận lệnh hoàn tác", is_touched=True)
            return self._mark()
        except device.PROBLEMS:
            self.leash.check()
            self.say(Kind.NOTE, "Mất kết nối, đang nối lại")
            self._reopen(RECONNECT, KNOCK_EVERY)
            return self._mark()

    def _redo_all(self, count, start):
        self.say(Kind.NOTE, "Chưa trùng bản trước, đang làm lại các việc vừa hoàn tác")
        for _ in range(count):
            if self._press(device.REDO) == start:
                return

    # ----- Hãng khác: gõ các lệnh ngược đã soạn -----

    def _undo_commands(self):
        commands = self._given(pack.COMMANDS).split("\x00")
        self.login = self._login()
        link = self._open(device.ScreenLink)
        for command in commands:
            self.leash.check()
            self.say(Kind.SENT, command)
            self.is_touched = True
            try:
                reply = link.send(command, True)
            except device.PROBLEMS as error:
                self.leash.check()
                raise SshProblem(f"Mất kết nối giữa chừng ({type(error).__name__})") from None
            self.say(Kind.OK if reply.is_ok else Kind.BAD, reply.text.strip()[:5000])
            if not reply.is_ok:
                raise Failed("Thiết bị báo lỗi ở một lệnh", is_touched=True)

    # ----- MikroTik: nạp nguyên file .backup -----

    def _restore(self):
        row = self.row
        data = pack.get_file(row, self.key)
        if data is None:
            raise Failed("Không mở được file khôi phục, duyệt lại")
        password = self._given(pack.FILE_PASSWORD)
        self.login = self._login()
        link = self._open()
        facts, file = link.facts(), row.copy.restore
        if not facts.firmware.startswith("7."):
            raise Failed("Khôi phục tự động mới thử với RouterOS 7, thiết bị này bản khác")
        if (facts.model, facts.firmware) != (file.model, file.firmware):
            raise Failed(
                f"File của {file.model}, RouterOS {file.firmware}. Thiết bị là {facts.model}, "
                f"RouterOS {facts.firmware}. Khác model hoặc phiên bản nên không nạp"
            )
        self.say(Kind.OK, f"Đúng model {facts.model}, RouterOS {facts.firmware}")
        name = link.upload(data)
        try:
            self.leash.check()
            self.say(Kind.SENT, "Nạp file .backup, thiết bị sẽ khởi động lại")
            asked, self.is_touched = time.monotonic(), True
            answer = link.load(name, password)
            if "fail" in answer.lower():
                self.is_touched = False
                raise Failed("Thiết bị không nhận file .backup")
        except (Failed, Stopped):
            self._clean(name)
            raise
        self._wait_for_boot(asked)
        self._clean(name)

    def _wait_for_boot(self, asked):
        """Nối được chưa đủ, phải thấy thiết bị vừa khởi động lại sau lúc nạp."""
        until = asked + BOOT_WAIT
        try:
            while time.monotonic() < until:
                link = self._reopen(until - time.monotonic(), KNOCK_EVERY)
                try:
                    uptime = link.uptime()
                except device.PROBLEMS:
                    continue
                if uptime is not None and uptime <= time.monotonic() - asked + SLACK:
                    took = round(time.monotonic() - asked)
                    self.say(Kind.OK, f"Thiết bị đã khởi động lại, mất {took} giây")
                    return
        except HostKeyChanged:
            raise SshProblem(
                "Đã nạp file, thiết bị đổi khoá SSH theo bản cũ. Bấm Mở SSH để xác nhận lại"
            ) from None
        except SshProblem as problem:
            raise SshProblem(
                f"Đã nạp file nhưng chưa vào lại được, mật khẩu có thể đã về như cũ. {problem}"
            ) from None
        raise SshProblem("Đã nạp file nhưng không thấy thiết bị khởi động lại")

    def _clean(self, name):
        try:
            self.link.remove(name)
        except device.PROBLEMS:
            self.say(Kind.NOTE, f"Chưa xoá được file {name}.backup trên thiết bị, xoá tay ở Files")


def move(row, **values):
    """Chỉ ghi các cột tài khoản của container này được sửa."""
    for name, value in values.items():
        setattr(row, name, value)
    Rollback.objects.filter(pk=row.pk).update(**values)


def close(row, state, note):
    now = timezone.now()
    move(row, state=state, note=note[:300], ended_at=now)
    # Quyền chỉ để làm đúng việc này, xong là thu hồi luôn.
    grants.end(Grant.objects.filter(pk=row.grant_id), "Đã làm xong", now)
    word = State(state).label.lower()
    record(AuditEvent.Action.RUN, f"{row}: {word}. {note}"[:500], obj=row, actor=row.user)


class Backs:
    """Phần hoàn tác, khôi phục trong vòng lặp của chay-lenh. Mỗi lúc một lần."""

    def __init__(self, pool):
        self.pool, self.live = pool, {}

    def tick(self):
        self._close_leftovers()
        stopped = set(
            Rollback.objects.filter(pk__in=list(self.live), stop_asked=True).values_list(
                "pk", flat=True
            )
        )
        for pk, leash in list(self.live.items()):
            leash.cut() if pk in stopped else leash.loosen()
        pulled = Brake.load().pulled_at
        changing = Run.objects.filter(state=Run.State.RUNNING, level=Level.CHANGE)
        waiting = Rollback.objects.filter(state=State.WAITING).order_by("asked_at")
        for row in waiting.select_related(
            "device", "grant__user", "user", "copy__restore", "copy__device", "entry__before"
        ):
            if row.stop_asked or (pulled and row.asked_at <= pulled):
                close(row, State.KEPT, "Đã bấm dừng. Thiết bị không bị thay đổi")
                continue
            if self.live or changing.exists():
                continue
            if problem := self._refusal(row):
                close(row, State.KEPT, f"{problem}. Thiết bị không bị thay đổi")
                record(AuditEvent.Action.BLOCKED, f"Không làm {row}: {problem}", obj=row)
                continue
            move(row, state=State.RUNNING, started_at=timezone.now())
            self.live[row.pk] = leash = Leash()
            self.pool.submit(self._work, row, leash)

    def _refusal(self, row):
        try:
            return refusal(row)
        except (SecretLost, VaultProblem):
            return "Chưa đọc được khoá đối chiếu chữ ký trong kho mật khẩu"

    def _work(self, row, leash):
        try:
            Work(row, leash).go()
        except Exception:
            log.exception("Lỗi khi hoàn tác, khôi phục")
        finally:
            self.live.pop(row.pk, None)
            if threading.current_thread() is not threading.main_thread():
                connection.close()

    def _close_leftovers(self):
        lost = Rollback.objects.filter(state=State.RUNNING).exclude(pk__in=list(self.live))
        for row in lost.select_related("device", "user", "copy"):
            is_touched = row.lines.filter(kind=Kind.SENT).exists()
            state = State.LEFT if is_touched else State.KEPT
            tail = "Xem lại thiết bị" if is_touched else "Thiết bị không bị thay đổi"
            close(row, state, f"{INTERRUPTED}. {tail}")
