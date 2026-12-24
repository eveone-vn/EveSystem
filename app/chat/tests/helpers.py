from assistant.models import AiSettings
from assistant.tests.helpers import AssistantTestCase
from brain.models import Entry, Page
from chat import actions, reading, runner
from chat.models import Step, Turn
from gateway.tests.fake import said


class ChatTestCase(AssistantTestCase):
    """AI giả trả lời đúng kịch bản đã soạn, mọi phần còn lại là thật."""

    def setUp(self):
        super().setUp()
        self.connect()

    def play(self, *rounds):
        """Mỗi vòng là một câu trả lời, hoặc danh sách công cụ AI xin dùng."""
        self.openai.answers.pop("/responses", None)
        for item in rounds:
            answer = said(item) if isinstance(item, str) else said(calls=item)
            self.openai.will("/responses", 200, answer)

    def ask(self, text="Xem giúp anh", *rounds, **more):
        """Hỏi rồi chạy bộ trợ lý tới khi xong hoặc phải chờ."""
        if rounds:
            self.play(*rounds)
        turn = actions.ask(self.user, text, **more)
        return self.go_on(turn)

    def go_on(self, turn):
        runner.tick()
        return Turn.objects.get(pk=turn.pk)

    def step(self, turn, at=-1):
        return list(turn.steps.all())[at]

    def page(self, title="Quy ước VLAN", body="VLAN 30 dành cho camera.", **more):
        page = Page(title=title, body=body, **more)
        page.save_version(self.user)
        return page

    def entry(self, row, kind="page", part=0):
        return Entry.objects.get(kind=kind, object_id=str(row.pk), part=part)

    def look(self, row, kind="page", part=0):
        """Như đã xem bản đã che của trang này từ trước."""
        seen, _, digest = reading.preview(self.entry(row, kind, part))
        seen.digest, seen.user = digest, self.user
        seen.save()

    def sent_text(self):
        """Mọi chữ AI nhận được ở lần gọi cuối."""
        return str(self.sent()[2])

    def off(self):
        setup = AiSettings.load()
        setup.is_on = False
        setup.save()


STATE, TURN = Step.State, Turn.State
