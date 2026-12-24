"""Kết quả kịch bản chỉ đọc mà trợ lý đã xin chạy: chờ xong, cho người dùng xem bản đã che, gửi AI.

Chữ thiết bị trả về là chữ tự do nên lần nào cũng phải xem trước khi gửi, giống trang gửi lần đầu.
"""

import hashlib
import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from assistant import gather
from runs.models import Event, Run

from . import actions
from .models import Step, Turn
from .room import Room

State = Step.State
# Bộ chạy lệnh tự bỏ yêu cầu để quá 5 phút. Lâu hơn mức này là nó không hoạt động.
TOO_LONG = timedelta(minutes=30)
SILENT = "Bộ chạy lệnh không trả lời, xem container chay-lenh"
KEPT = "Người dùng xem kết quả rồi, chọn không gửi."


def _run_of(step):
    found = Run.objects.select_related("version").prefetch_related("targets__device")
    return found.filter(pk=step.result["run"]).first()


def _original(step):
    """Đúng những gì thiết bị trả lời, đã bỏ mật khẩu từ lúc ghi, đã cắt cho vừa một câu."""
    run = _run_of(step)
    targets = list(run.targets.all())
    room, parts = gather.MOST_READ // len(targets), [f"Kết quả kịch bản {run}"]
    for target in targets:
        lines = [f"Thiết bị {target.device}: {target.get_state_display()}. {target.note}".strip()]
        for event in target.events.all():
            if event.kind == Event.Kind.SENT:
                lines.append(f"> {event.command}")
            elif event.text:
                lines.append(event.text)
        parts.append(gather.cut("\n".join(lines), room))
    text = "\n\n".join(parts)
    for more in step.result.get("hide", ()):
        text = re.sub(re.escape(more), gather.HIDDEN, text, flags=re.IGNORECASE)
    return gather.unfence(text)


def preview(step):
    """(bản gốc, bản đã che, dấu của bản đã che)."""
    text = _original(step)
    masked = Room(step.turn).masker.mask(text)
    return text, masked, hashlib.sha256(masked.text.encode()).hexdigest()


def _has_reply(run):
    kinds = (Event.Kind.OK, Event.Kind.BAD)
    return Event.objects.filter(target__run=run, kind__in=kinds).exists()


def _locked(step):
    turn = Turn.objects.select_for_update().filter(pk=step.turn_id, state=Turn.State.HELD).first()
    return turn, turn and turn.steps.select_for_update().filter(pk=step.pk, state=State.RUN).first()


def collect(now=None):
    """Lần chạy nào xong thì chuyển sang bước xem kết quả. Bộ trợ lý gọi mỗi nhịp."""
    now = now or timezone.now()
    for waiting in Step.objects.filter(state=State.RUN):
        run = _run_of(waiting)
        if run and run.is_live and now - run.asked_at < TOO_LONG:
            continue
        with transaction.atomic():
            turn, step = _locked(waiting)
            if step is None:
                continue
            if run is None or run.is_live:
                step.state, step.output = State.WRONG, f"Không làm được: {SILENT}"
                step.result["error"] = SILENT
            elif _has_reply(run):
                step.state = State.LOOK
            else:
                # Chưa gửi được lệnh nào thì chỉ có lời của EveSystem, không cần xem trước.
                room = Room(turn)
                step.state, step.result["error"] = State.WRONG, run.note or "Không chạy được"
                step.output = room.cover(f"Không chạy được. {_original(step)}\n{run.note}")
                room.save()
            step.save()
            actions.go_on(turn)


def _looking(user, pk):
    turn, step = actions.held(user, pk)
    if step is None or step.state != State.LOOK or "run" not in step.result:
        return None, None
    return turn, step


@transaction.atomic
def allow(user, pk, digest):
    """Gửi đúng bản đang xem cho trợ lý."""
    turn, step = _looking(user, pk)
    if step is None:
        return False
    _, masked, now = preview(step)
    if masked.blocked or digest != now:
        return False
    room = Room(turn)
    step.state, step.output = State.DONE, room.cover(_original(step))
    step.save()
    # Nhật ký trên thiết bị có chữ do người ngoài tạo ra, ví dụ tên đăng nhập dò mật khẩu.
    room.chat.read_outside = True
    room.save()
    actions.go_on(turn)
    return True


@transaction.atomic
def refuse(user, pk):
    turn, step = _looking(user, pk)
    if step is None:
        return False
    step.state, step.output, step.result["kept"] = State.DONE, KEPT, True
    step.save()
    actions.go_on(turn)
    return True


@transaction.atomic
def hide_more(user, pk, text):
    """Che thêm một đoạn ở kết quả này. Trả về số chỗ khớp."""
    _, step = _looking(user, pk)
    if step is None:
        return 0
    count = len(re.findall(re.escape(text), _original(step), re.IGNORECASE))
    if count:
        step.result["hide"] = [*step.result.get("hide", ()), text]
        step.save()
    return count
