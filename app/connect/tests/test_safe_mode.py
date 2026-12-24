from django.test import SimpleTestCase

from connect.safe_mode import BUSY, CTRL_X, OFF, ON, WAIT, SafeMode

from .test_sessions import SessionTestCase

# Chữ thật của RouterOS 7.24.8, có mã màu.
NAME = b"[\x1b[m\x1b[36madmin\x1b[m@\x1b[m\x1b[32mRT-1\x1b[m] "
FREE = b"\r\r\r\r\x1b[9999B\x1b[K" + NAME + b"\x1b[m\x1b[36m/ip/firewall/filter\x1b[m> "
SAFE = (
    b"\r\nTaking Safe Mode session... Success!\r\n\r\x1b[9999B\x1b[K\x1b[m\x1b[32m[\x1b[m\x1b[36m"
    b"admin\x1b[m\x1b[32m@RT-1]\x1b[m \x1b[m\x1b[32m<SAFE>\x1b[m \x1b[c"
)
TAKEN = (
    b"\r\nSafe Mode is taken by current user in another session.\r\n"
    b"Unroll, release or abort [u/r]? "
)


class FeedTests(SimpleTestCase):
    def setUp(self):
        self.safe = SafeMode()

    def on(self):
        self.assertEqual(self.safe.feed(b"MikroTik RouterOS 7.24.8\r\n"), b"")
        self.assertEqual(self.safe.feed(FREE), CTRL_X)
        # Dấu nhắc in lại lần nữa thì không bấm thêm, bấm hai lần là tắt mất.
        self.assertEqual(self.safe.feed(FREE), b"")
        self.assertEqual(self.safe.feed(SAFE), b"")
        self.assertEqual(self.safe.state, ON)

    def test_turned_on_at_the_first_prompt(self):
        self.on()

    def test_prompt_split_in_two(self):
        self.assertEqual(self.safe.feed(FREE[:30]), b"")
        self.assertEqual(self.safe.feed(FREE[30:]), CTRL_X)

    def test_keep_then_on_again(self):
        self.on()
        self.safe.typed(b"add ch")
        self.assertFalse(self.safe.is_dirty)
        self.safe.typed(b"ain=input\r")
        self.assertTrue(self.safe.is_dirty)
        self.assertEqual(self.safe.keep(), CTRL_X)
        self.assertEqual((self.safe.state, self.safe.keep()), (WAIT, b""))
        self.assertEqual(self.safe.feed(FREE), CTRL_X)
        self.assertEqual((self.safe.kept, self.safe.is_dirty), (1, False))
        self.safe.feed(FREE)
        self.safe.feed(SAFE)
        self.assertEqual(self.safe.state, ON)

    def test_answer_of_the_last_command_comes_after_keep(self):
        self.on()
        self.safe.typed(b"x\r")
        self.safe.keep()
        self.safe.feed(SAFE)
        self.assertEqual(self.safe.state, WAIT)
        self.assertEqual(self.safe.feed(FREE), CTRL_X)
        self.safe.feed(SAFE)
        self.assertEqual((self.safe.state, self.safe.kept), (ON, 1))

    def test_keep_before_leaving(self):
        self.on()
        self.safe.typed(b"x\r")
        self.assertEqual(self.safe.keep(is_last=True), CTRL_X)
        self.assertEqual(self.safe.feed(FREE), b"")
        self.assertEqual((self.safe.state, self.safe.is_dirty), (OFF, False))

    def test_someone_else_has_it(self):
        self.safe.feed(FREE)
        self.assertEqual(self.safe.feed(TAKEN), b"d")
        self.assertEqual(self.safe.feed(FREE), b"")
        self.assertEqual(self.safe.state, BUSY)
        self.assertEqual(self.safe.turn_on(), CTRL_X)
        self.safe.feed(SAFE)
        self.assertEqual(self.safe.state, ON)

    def test_user_turns_it_off(self):
        self.on()
        self.assertEqual(self.safe.feed(FREE), b"")
        self.assertEqual(self.safe.state, OFF)


class SessionSafeModeTests(SessionTestCase):
    def setUp(self):
        super().setUp()
        self.fw.vendor = "MikroTik"
        self.fw.save()
        self.switch.safe, self.switch.prompt = False, "[eve@RT] > "
        self.add_admin()
        self.knows_key()

    async def reach(self, browser, state, dirty=False):
        while True:
            message = await browser.hear("safe")
            self.assertEqual(message["t"], "safe", message)
            if (message["state"], message["dirty"]) == (state, dirty):
                return message

    def test_keep_and_leave(self):
        async def play(browser):
            await self.reach(browser, "bat")
            await browser.type(b"add x\r")
            await self.reach(browser, "bat", dirty=True)
            await browser.say("keep")
            self.assertEqual((await self.reach(browser, "bat"))["kept"], 1)
            await browser.type(b"add y\r")
            await self.reach(browser, "bat", dirty=True)
            await browser.say("stop", keep=True)

        reason = self.run_browser(self.new_session(), play)
        self.assertEqual(reason, "Đã ngắt kết nối, đã giữ thay đổi")
        self.assertFalse(self.switch.safe)

    def test_leave_without_keeping(self):
        async def play(browser):
            await self.reach(browser, "bat")
            await browser.type(b"add x\r")
            await self.reach(browser, "bat", dirty=True)
            await browser.say("stop")

        reason = self.run_browser(self.new_session(), play)
        self.assertIn("Chưa bấm Giữ thay đổi", reason)
        self.assertTrue(self.switch.safe)

    def test_page(self):
        session = self.new_session()
        self.assertContains(self.client.get(session.get_absolute_url()), "Giữ thay đổi")
        self.fw.vendor = "FortiGate"
        self.fw.save()
        page = self.client.get(session.get_absolute_url())
        self.assertContains(page, "set cfg-save revert")
        self.assertNotContains(page, "Giữ thay đổi")
