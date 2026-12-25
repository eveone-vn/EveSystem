"""Nội dung hộp thoại của Trợ lý Eve, giữ trong phiên đăng nhập nên sang trang khác vẫn còn.

Chỉ giữ mã của từng dòng, ví dụ canh-bao, bao-cao:tuan, viec:12, cau:55. Số liệu của nút nhanh đọc
lại mỗi lần mở hộp nên không bao giờ hiện số cũ. Đăng xuất là hết.
"""

from django.template.loader import render_to_string
from django.urls import reverse

from accounts.roles import can_open
from assistant.models import AiSettings
from chat.models import Turn
from monitor.prometheus import PrometheusDown
from work.models import Task

from .answers import BUTTONS
from .models import Choice

KEY = "robot"
MOST = 12
TASK, TURN = "viec", "cau"


def ai_ready(user):
    return can_open(user, reverse("tro-chuyen")) and AiSettings.load().is_on


def buttons_of(user):
    """Các nút người này chọn, đúng thứ tự, bỏ nút không có quyền."""
    choice = Choice.objects.filter(user=user).first()
    keys = BUTTONS if choice is None or choice.buttons is None else choice.buttons
    rows = [BUTTONS[key] for key in keys if key in BUTTONS]
    return [row for row in rows if row.can_use(user)]


class Talk:
    def __init__(self, request):
        self.request, self.user = request, request.user
        self.state = request.session.get(KEY) or {"rows": []}

    def save(self, **change):
        self.state |= change
        self.request.session[KEY] = self.state

    def add(self, name, more=""):
        """Nút bấm lại thì chỉ giữ câu trả lời mới nhất."""
        rows = self.state["rows"]
        if name not in (TASK, TURN):
            rows = [row for row in rows if row.partition(":")[0] != name]
        key = f"{name}:{more}" if more else name
        self.save(rows=[*rows, key][-MOST:])
        return key

    def clear(self):
        self.request.session.pop(KEY, None)

    def has(self, key):
        return key in self.state["rows"]

    def html(self):
        return "".join(self.draw(key) for key in self.state["rows"])

    def draw(self, key):
        """Dòng không còn, không còn quyền xem thì bỏ qua."""
        name, _, more = key.partition(":")
        if name == TURN:
            return self._turn(more)
        if name == TASK:
            task = Task.objects.filter(pk=more, assignee=self.user).first()
            return self._render("task", name=key, task=task) if task else ""
        button = BUTTONS.get(name)
        if not button or not button.can_use(self.user):
            return ""
        try:
            found = button.build(self.user, more)
        except PrometheusDown:
            return self._render("down", name=name, button=button)
        return self._render(name.replace("-", "_"), name=name, button=button, **found)

    def _turn(self, pk):
        rows = Turn.objects.select_related("chat").defer("image")
        turn = rows.filter(pk=pk, chat__user=self.user, chat__deleted_at=None).first()
        return self._render("turn", name=f"{TURN}:{pk}", turn=turn, chat=turn.chat) if turn else ""

    def _render(self, template, **context):
        return render_to_string(f"robot/{template}.html", context, self.request)
