"""Trang Kết nối Model AI: từng loại thẻ, thứ tự dùng, tự chuyển thẻ, chọn model việc nền."""

import logging
import time
from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.utils import timezone

from assistant import calling, cards, client, picks, prices
from assistant.models import AiCard, AiKey, AiSettings, Ask, State
from audit.models import AuditEvent
from delivery.models import Delivery, DeliverySettings
from gateway.net import AiError
from gateway.tests.fake import claude_said, ollama_said, said

from .helpers import API_KEY, AssistantTestCase

PAGE = "/hoi-ai/ket-noi"
CLAUDE_KEY = "sk-ant-" + "thu" * 10
LIMIT = {"error": {"type": "usage_limit_reached"}}


class ConnectTestCase(AssistantTestCase):
    def do(self, act, **data):
        """Bấm một nút trên trang. Dấu gạch dưới đổi thành gạch ngang như tên ô nhập."""
        data = {name.replace("_", "-"): value for name, value in data.items()}
        return self.client.post(f"{PAGE}/{act}", data, follow=True)

    def order(self):
        return list(AiCard.objects.values_list("way", flat=True))

    def openai_lists(self, *names):
        self.openai.will("api.openai.com/v1/models", 200, {"data": [{"id": n} for n in names]})

    def ask_back(self):
        return self.finish(self.start(job="hoi", text="Vì sao mất VPN"))


class KeyTests(ConnectTestCase):
    def test_first_visit_shows_every_tile(self):
        page = self.client.get(PAGE)
        self.assertEqual((len(page.context["tiles"]), page.context["cards"]), (12, []))
        self.assertContains(page, "Chưa có Model nào được kết nối")
        self.assertContains(page, "Kết nối thêm nhà cung cấp (12)")

    def test_key_is_tested_then_saved_and_never_shown_or_logged(self):
        page = self.do("them-key", the="openai", gia_tri="abc")
        self.assertContains(page, "Key có ký tự lạ hoặc quá ngắn")
        self.openai_lists("gpt-6-luna", "gpt-6.2-sol")
        self.openai.will("/responses", 200, said("OK"))
        with self.assertLogs(level="INFO") as logs:
            page = self.do("them-key", the="openai", gia_tri=f" {API_KEY}\n", ten="Key công ty")
            logging.getLogger("eve.thu").info("xong")
        self.assertContains(page, "Đã kiểm tra và lưu")
        self.assertContains(page, "Key công ty")
        self.assertContains(page, f"••••{API_KEY[-4:]}")
        for place in (page.content.decode(), logs.output, list(AuditEvent.objects.values())):
            self.assertNotIn(API_KEY, str(place))
        self.assertNotIn(API_KEY, str([list(m.objects.values()) for m in (AiCard, AiKey)]))
        card = AiCard.objects.get()
        self.assertEqual((card.used_model, card.keys.get().slot), ("gpt-6.2-sol", "main"))

    def test_refused_key_is_not_saved_and_the_form_stays_open(self):
        self.openai.will("api.openai.com/v1/models", 401, {})
        page = self.do("them-key", the="openai", gia_tri=API_KEY, ten="Dở")
        self.assertEqual(AiCard.objects.count(), 0)
        self.assertEqual(client.call("state")["slots"], {})
        self.assertEqual(
            (page.context["opened"], page.context["trouble"].typed["ten"]), ("openai", "Dở")
        )
        self.assertNotContains(page, API_KEY)

    def test_second_key_change_order_rename_switch_off_remove(self):
        self.pay()
        self.openai_lists("gpt-6.2-sol")
        self.openai.will("/responses", 200, said("OK"))
        self.do("them-key", the="openai", gia_tri=API_KEY + "hai")
        first, second = AiKey.objects.all()
        self.assertRegex(second.slot, r"^[a-z0-9]{8}$")
        self.do("doi-cho-key", khoa=second.pk, huong="len")
        self.assertEqual(list(AiKey.objects.all()), [second, first])
        self.do("ten-key", khoa=second.pk, ten="  Key   hai ")
        self.do("bat-key", khoa=first.pk)
        second.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual((second.label, first.is_on), ("Key hai", False))
        self.do("doi-key", khoa=second.pk, gia_tri=API_KEY + "moi")
        self.assertEqual(client.call("state")["slots"]["openai"][second.slot]["last4"], "umoi")
        self.do("go-key", khoa=second.pk)
        self.assertEqual(self.order(), ["openai"])
        self.do("go-key", khoa=first.pk)
        self.assertEqual((self.order(), client.call("state")["slots"]), ([], {}))

    def test_deepseek_needs_the_notice(self):
        page = self.do("them-key", the="deepseek", gia_tri=API_KEY)
        self.assertContains(page, "Đánh dấu Tôi đã hiểu")
        self.assertEqual(self.openai.calls, [])
        self.openai.will("/models", 200, {"data": [{"id": "deepseek-flash"}]})
        with mock.patch("gateway.server.Gateway._try"):
            page = self.do("them-key", the="deepseek", gia_tri=API_KEY, hieu="1")
        self.assertContains(page, "Đã xác nhận cảnh báo")

    def test_unknown_things_are_404(self):
        self.pay()
        for act, data in (
            ("khong-co", {}),
            ("them-key", {"the": "khac"}),
            ("model", {"the": "gemini"}),
            ("go-key", {"khoa": "999"}),
            ("go-key", {"khoa": "x"}),
            ("dang-nhap", {"the": "openai"}),
            ("dia-chi", {"the": "openai", "dia-chi": "https://a.vn"}),
            ("muc", {"the": "openai", "muc": "sieu"}),
        ):
            self.assertEqual(self.client.post(f"{PAGE}/{act}", data).status_code, 404, act)
        self.assertEqual(self.client.get(f"{PAGE}/ngat").status_code, 405)

    def test_only_super_admin(self):
        self.user.is_superuser = False
        self.user.save()
        for path in (PAGE, f"{PAGE}/model/openai", f"{PAGE}/cho"):
            self.assertIn(self.client.get(path).status_code, (302, 403, 404), path)
        self.assertIn(self.client.post(f"{PAGE}/bat-tat").status_code, (302, 403, 404))

    def test_leftover_key_is_adopted_switched_off(self):
        key = bytes.fromhex(client._key())
        self.gateway.vault.change(key, claude=CLAUDE_KEY)
        page = self.client.get(PAGE)
        self.assertContains(page, "đang tắt")
        self.assertEqual((AiKey.objects.get().is_on, calling.for_chat().steps), (False, []))

    def test_gateway_down(self):
        self.pay()
        with self.settings(AI_GATEWAY_URL="http://127.0.0.1:9"):
            self.assertContains(self.client.get(PAGE), "Cổng AI không trả lời")
            self.assertContains(self.do("kiem-tra", the="openai"), "Cổng AI không trả lời")
            self.assertIn("Cổng AI không trả lời", self.finish(self.start(text="Lỗi")).error)

    def test_try_out(self):
        self.connect()
        self.will_say("Kết nối AI hoạt động.")
        self.client.post(f"{PAGE}/thu")
        self.run_all()
        ask = Ask.objects.get()
        self.assertEqual((ask.state, ask.model), (State.DONE, "gpt-goi"))


class SignInTests(ConnectTestCase):
    def code_way(self):
        code = {"device_auth_id": "d", "user_code": "WXYZ-12345", "interval": 0.01}
        self.openai.will("/usercode", 200, code)
        self.openai.will("/deviceauth/token", 403, {})
        return self.do("dang-nhap", the="chatgpt", cach="code")

    def test_short_code(self):
        page = self.code_way()
        self.assertContains(page, "WXYZ-12345")
        self.assertContains(page, "https://auth.openai.com/codex/device")
        self.assertEqual(self.client.get(f"{PAGE}/cho").status_code, 204)
        self.assertContains(self.do("huy"), "Đã huỷ")
        self.assertEqual(self.client.get(f"{PAGE}/cho")["HX-Refresh"], "true")

    def test_browser_way_keeps_the_box_open_after_a_wrong_paste(self):
        page = self.do("dang-nhap", the="chatgpt", cach="browser")
        self.assertContains(page, "https://auth.openai.com/oauth/authorize?")
        page = self.do(
            "dan-ma", the="chatgpt", ma="http://localhost:1455/auth/callback?code=a&state=b"
        )
        self.assertEqual(page.context["opened"], "chatgpt")
        self.assertTrue(page.context["trouble"].text)

    def test_finished_sign_in_joins_the_order_with_its_name(self):
        self.code_way()
        self.client.get(PAGE)
        session = self.client.session
        session["ai-ten-moi"] = ["chatgpt", "main", "Tài khoản anh"]
        session.save()
        self.do("huy")
        session = self.client.session
        session["ai-ten-moi"] = ["chatgpt", "main", "Tài khoản anh"]
        session.save()
        self.connect()
        AiCard.objects.all().delete()
        page = self.client.get(PAGE)
        self.assertContains(page, "Đã kết nối ChatGPT")
        self.assertContains(page, "Tài khoản anh")
        self.assertContains(page, "gói Plus")
        for word in ("refresh-thu", "Bearer"):
            self.assertNotContains(page, word)
        self.assertEqual(self.finish(self.start(text="Lỗi")).way, "chatgpt")

    def test_claude_code_needs_its_container(self):
        self.assertContains(self.client.get(PAGE), "COMPOSE_PROFILES=claude-code")

    def test_reminder_before_a_token_ends(self):
        DeliverySettings(pk=1, chat_kind="telegram", telegram_chat="1").save()
        setup = DeliverySettings.load()
        setup.set_secret("telegram", "khoa")
        setup.save()
        card, today = self.card("claude_code"), date(2027, 1, 1)
        AiKey.objects.filter(card=card).update(expires_on=today + timedelta(days=20))
        told = []
        for days in range(21):
            cards.remind(today + timedelta(days=days))
            told.append(Delivery.objects.count())
        self.assertEqual((told[5], told[6], told[16], told[17], told[20]), (0, 1, 1, 2, 2))


class AddressTests(ConnectTestCase):
    def test_ollama(self):
        for bad, words in (
            ("", "Nhập địa chỉ"),
            ("http://localhost:11434", "Nhập IP của máy chạy Ollama"),
            ("http://8.8.8.8:11434", "phải là IP nội bộ"),
            ("10.0.0.5", "Không tới được Ollama"),
        ):
            page = self.client.post(f"{PAGE}/dia-chi?tab=rieng", {"the": "ollama", "dia-chi": bad})
            self.assertContains(page, words)
        self.assertEqual(self.order(), [])
        self.openai.will("/api/tags", 200, {"models": [{"name": "qwen3:8b"}]})
        self.do("dia-chi", the="ollama", dia_chi="10.0.0.5/")
        card = AiCard.objects.get()
        self.assertEqual((card.address, card.used_model), ("http://10.0.0.5:11434", "qwen3:8b"))
        self.openai.will("/api/chat", 200, ollama_said("Xong", tokens=(1_000_000, 9)))
        ask = self.finish(self.start(text="Lỗi ở 10.1.2.3"))
        self.assertEqual((ask.answer, ask.model, ask.cost), ("Xong", "qwen3:8b", 0))
        # Ở trong mạng nội bộ vẫn che như gửi ra ngoài.
        self.assertNotIn("10.1.2.3", str(self.openai.calls[-1][2]))
        self.assertContains(self.client.get(f"{PAGE}?tab=rieng"), "qwen3:8b")
        self.do("ngat", the="ollama")
        self.assertEqual(self.order(), [])

    def test_bridge_key_does_not_follow_to_another_host(self):
        self.pay("openai_compat", address="http://10.0.0.6:8000/v1", names=["tu-che"])
        page = self.do("dia-chi", the="openai_compat", dia_chi="http://10.0.0.9:8000/v1", model="a")
        self.assertContains(page, "Địa chỉ đổi thì nhập lại key")
        self.assertEqual(self.openai.calls, [])

    def test_inside_bridge_is_free_outside_is_paid(self):
        inside = self.card("openai_compat", address="http://10.0.0.6:8000/v1", names=["a"])
        outside = self.card("anthropic_compat", address="https://cong.vi-du.vn", names=["a"])
        self.assertEqual((inside.is_paid, outside.is_paid), (False, True))
        self.assertEqual(prices.of(outside, "a"), (10, 50, "guessed"))
        self.assertContains(self.client.get(PAGE), "Chưa biết giá model này")
        self.do("gia", the="anthropic_compat", vao="0,5", ra="2")
        outside.refresh_from_db()
        self.assertEqual(prices.of(outside, "a"), (Decimal("0.5"), 2, "typed"))
        self.assertContains(self.do("gia", the="anthropic_compat", vao="x", ra="2"), "bằng số")


class SettingTests(ConnectTestCase):
    def setUp(self):
        super().setUp()
        self.connect()
        self.pay()
        self.pay("claude", value=CLAUDE_KEY)

    def test_order(self):
        self.assertContains(
            self.do("doi-cho", the="claude", huong="dau"), "Anthropic API giờ là MAIN"
        )
        self.assertEqual(self.order(), ["claude", "chatgpt", "openai"])
        self.do("doi-cho", the="claude", huong="xuong")
        self.do("doi-cho", the="openai", huong="xuong")
        self.assertEqual(self.order(), ["chatgpt", "claude", "openai"])
        self.do("thu-tu", thu_tu="openai,chatgpt,claude")
        self.assertEqual(self.order(), ["openai", "chatgpt", "claude"])
        for bad in ("openai", "openai,openai,claude", "openai,chatgpt,groq"):
            self.assertContains(self.do("thu-tu", thu_tu=bad), "vừa đổi ở tab khác")
        self.assertTrue(AuditEvent.objects.filter(summary__startswith="Thứ tự dùng AI").exists())

    def test_model_and_effort_reach_the_maker(self):
        self.do("doi-cho", the="openai", huong="dau")
        self.openai_lists("gpt-6-luna", "gpt-6.2-sol")
        page = self.client.get(f"{PAGE}/model/openai")
        self.assertContains(page, "mặc định (gpt-6.2-sol)")
        self.assertContains(page, "Danh sách lấy trực tiếp từ OpenAI")
        calls = len(self.openai.calls)
        self.client.get(f"{PAGE}/model/openai")
        self.assertEqual(len(self.openai.calls), calls)
        self.client.get(f"{PAGE}/model/openai?lai=1")
        self.assertEqual(len(self.openai.calls), calls + 1)
        self.assertContains(self.do("model", the="openai", model="la"), "không có trong danh sách")
        self.do("model", the="openai", model="gpt-6-luna")
        self.do("muc", the="openai", muc="high")
        self.will_say("Xong")
        ask = self.ask_back()
        body = self.sent()[2]
        self.assertEqual((ask.model, ask.effort), ("gpt-6-luna", "high"))
        self.assertEqual((body["model"], body["reasoning"]["effort"]), ("gpt-6-luna", "high"))

    def test_background_choice(self):
        self.do("nen", che_do="co-dinh", the="claude")
        self.do("model-nen", the="claude", model="claude-haiku-5-5")
        self.do("nen", muc="low")
        setup = AiSettings.load()
        kept = (setup.bg_auto, setup.bg_way, setup.bg_model, setup.bg_effort)
        self.assertEqual(kept, (False, "claude", "claude-haiku-5-5", "low"))
        steps = calling.for_background(setup, "mid").steps
        self.assertEqual([s.card.way for s in steps], ["claude", "chatgpt", "openai", "claude"])
        self.do("ngat", the="claude")
        self.assertTrue(AiSettings.load().bg_auto)

    def test_limit_and_switch(self):
        self.do("tran", tran="5")
        self.assertEqual(AiSettings.load().monthly_usd, 5)
        self.assertContains(self.do("tran", tran="0"), "Trần từ 1 tới 500")
        self.assertContains(self.do("bat-tat"), "Đã tắt AI")
        self.assertContains(self.do("bat-tat", bat="1"), "Đã bật AI")


class RouteTests(ConnectTestCase):
    def ways(self, route):
        return [step.card.way for step in route.steps]

    def test_moves_on_at_the_limit_and_says_why(self):
        self.connect()
        self.pay("claude", value=CLAUDE_KEY)
        self.openai.will("/responses", 429, LIMIT)
        self.openai.will("/v1/messages", 200, claude_said("Từ Claude"))
        ask = self.ask_back()
        self.assertEqual((ask.answer, ask.way), ("Từ Claude", "claude"))
        self.assertEqual(ask.detour, "Đang dùng Anthropic API vì ChatGPT hết lượt")
        self.assertContains(self.client.get(ask.get_absolute_url()), ask.detour)
        # Thẻ đang nghỉ xuống cuối, không gọi lại cho tới khi hết giờ nghỉ.
        self.assertEqual(self.ways(calling.for_chat()), ["claude", "chatgpt"])
        self.assertContains(self.client.get(PAGE), "Hết lượt, mở lại")
        self.do("dung-lai", the="chatgpt")
        self.assertEqual(self.ways(calling.for_chat()), ["chatgpt", "claude"])

    def test_next_key_of_the_same_card_is_quiet(self):
        self.pay()
        self.pay(slot="abcd1234", value=API_KEY + "hai")
        self.openai.will("/responses", 401, {})
        first = self.ask_back()
        self.assertIn("Bearer " + API_KEY + "hai", str(self.openai.calls[-1][1]))
        self.assertEqual(first.state, State.FAILED)
        AiKey.objects.update(rests={})
        AiKey.objects.filter(slot="main").update(rests={"gpt-6.2-sol": [time.time() + 60, "limit"]})
        self.will_say("Xong")
        self.assertEqual(self.ask_back().detour, "")

    def test_no_switch_after_the_answer_has_begun(self):
        self.connect()
        self.pay("claude", value=CLAUDE_KEY)
        half = b'data: {"type":"response.output_text.delta","delta":"a"}\n\n'
        self.openai.will("/responses", 200, half)
        ask = self.ask_back()
        self.assertEqual((ask.state, ask.way), (State.FAILED, "chatgpt"))

    def test_chat_waits_when_a_maker_is_down_background_moves_on(self):
        self.connect()
        self.pay("claude", value=CLAUDE_KEY)
        self.openai.will("/responses", 503, {})
        self.openai.will("/v1/messages", 200, claude_said("Từ Claude"))
        self.assertEqual(self.ask_back().state, State.FAILED)
        AiKey.objects.update(rests={})
        self.assertEqual(self.finish(self.start(text="Lỗi")).way, "claude")

    def test_money_cap_skips_to_a_free_card(self):
        self.pay()
        self.connect()
        Ask.objects.create(job="test", title="x", way="openai", cost=20, started_at=timezone.now())
        self.will_say("Từ gói")
        ask = self.ask_back()
        self.assertEqual((ask.way, ask.cost), ("chatgpt", 0))
        self.assertIn("đã tới trần tiền", ask.detour)

    def test_pinned_local_card_never_goes_out(self):
        self.connect()
        self.card("ollama", address="http://10.0.0.5:11434", listed=[["qwen3:8b", None]])
        self.assertEqual(self.ways(calling.for_chat("ollama")), ["ollama"])
        self.assertEqual(self.ways(calling.for_chat("chatgpt")), ["chatgpt", "ollama"])
        self.assertEqual(self.ways(calling.for_chat("groq")), ["chatgpt", "ollama"])

    def test_paid_ways_share_one_limit(self):
        self.pay("claude", value=CLAUDE_KEY)
        body = claude_said("Xong", tokens=(1_000_000, 100_000))
        self.openai.will("/v1/messages", 200, body)
        ask = self.finish(self.start(text="Lỗi"))
        self.assertEqual((ask.answer, ask.model), ("Xong", "claude-opus-5-6"))
        self.assertEqual((ask.cost, AiSettings.spent()), (Decimal("6"), Decimal("6")))

    def test_review_names_every_place_the_text_may_go(self):
        self.connect()
        self.pay("claude", value=CLAUDE_KEY)
        page = self.client.get(self.start(text="Lỗi").get_absolute_url())
        self.assertEqual([s.card.way for s in page.context["steps"]], ["chatgpt", "claude"])
        self.assertContains(page, "Dự phòng 1")

    def test_nothing_connected(self):
        self.assertIn("Chưa có Model nào dùng được", self.finish(self.start(text="Lỗi")).error)


class PickTests(ConnectTestCase):
    picks_models = True
    NAMES = ("gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol")

    def test_main_picks_once_then_background_uses_it(self):
        self.pay()
        self.openai_lists(*self.NAMES)
        self.will_say(
            {"ladder": [*self.NAMES, "la"], "light": "gpt-6-luna", "mid": "gpt-6.1-terra"}
        )
        AiSettings(pk=1).save()
        self.run_all()
        self.assertEqual(Ask.objects.get().state, State.DONE)
        kept = AiSettings.load().picks["openai"]
        self.assertEqual((kept["light"], kept["ladder"]), ("gpt-6-luna", list(self.NAMES)))
        calls = len(self.openai.calls)
        self.run_all()
        self.assertEqual(len(self.openai.calls), calls)
        models = [s.model for s in calling.for_background(AiSettings.load(), "light").steps]
        self.assertEqual(models, list(self.NAMES))
        self.assertContains(self.client.get(PAGE), "Model nhẹ: gpt-6-luna")

    def test_bad_answer_waits_an_hour(self):
        self.pay()
        self.openai_lists(*self.NAMES)
        self.will_say("Không biết")
        AiSettings(pk=1).save()
        self.run_all()
        self.run_all()
        self.assertEqual(Ask.objects.count(), 1)
        picks.refresh(time.time() + 3700)
        self.assertEqual(Ask.objects.count(), 2)

    def test_read(self):
        names = list(self.NAMES)
        self.assertEqual(
            picks.read({"ladder": names, "light": names[2], "mid": names[0]}, names)["light"],
            names[0],
        )
        self.assertEqual(picks.read({"light": 5, "ladder": "x"}, names)["ladder"], [])


class MoveTests(ConnectTestCase):
    def move(self, **values):
        AiSettings(pk=1, **values).save()
        import_module("assistant.migrations.0005_chuyen_the_cu").move(apps, None)
        rows = AiKey.objects.select_related("card").order_by("card__position")
        return [(row.card.way, row.is_on, row.card.used_model) for row in rows]

    def test_chosen_way_becomes_main_others_stay_off(self):
        found = self.move(way="deepseek", listed=["gpt-goi"], ollama_url="http://10.0.0.5:11434")
        self.assertEqual(
            found,
            [
                ("deepseek", True, "deepseek-flash"),
                ("chatgpt", False, "gpt-goi"),
                ("ollama", False, ""),
            ],
        )
        self.assertTrue(AiCard.objects.get(way="deepseek").agreed_at)

    def test_nothing_connected_yet(self):
        self.assertEqual(self.move(way="chatgpt"), [])


class ErrorTests(ConnectTestCase):
    def test_switches_only_for_listed_kinds(self):
        self.assertNotIn("refused", calling.CHAT_SWITCHES + calling.BACKGROUND_SWITCHES)
        with self.assertRaises(AiError):
            cards.add_key("ollama", "x")
