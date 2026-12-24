from django.test import SimpleTestCase

from playbooks import content as contents
from playbooks.examples import EXAMPLES
from playbooks.inputs import BadValue, clean
from playbooks.rules import Level, Refused, check

ADD = '/ip firewall address-list add list=EVE-Chan address={ip} comment="{ly_do}"'
REMOVE = "/ip firewall address-list remove [find list=EVE-Chan address={ip}]"


def step(**extra):
    return {
        "platform": "mikrotik",
        "title": "Thêm IP vào danh sách chặn",
        "command": ADD,
        "expect": "ok",
        "value": "",
        "undo": REMOVE,
        "no_undo": "",
    } | extra


def block_ip(**extra):
    return {
        "name": "Chặn một IP",
        "summary": "Khi thấy IP lạ dò cổng",
        "inputs": [
            {"key": "ip", "label": "IP cần chặn", "type": "public-ip", "choices": []},
            {"key": "ly_do", "label": "Lý do", "type": "note", "choices": []},
        ],
        "steps": [step()],
    } | extra


def read_only(**extra):
    steps = [step(title="Xem phiên bản", command="/system resource print", undo="")]
    return block_ip(name="Xem phiên bản", inputs=[], steps=steps) | extra


class ContentTests(SimpleTestCase):
    def refused(self, content, message, where="steps"):
        with self.assertRaises(contents.Problem) as found:
            contents.check(content)
        self.assertIn(message, found.exception.message)
        self.assertEqual(found.exception.where, where)

    def test_level(self):
        self.assertEqual(contents.check(block_ip()), Level.CHANGE)
        self.assertEqual(contents.check(read_only()), Level.READ)

    def test_examples_are_all_allowed(self):
        for platform, commands in EXAMPLES.items():
            for command in commands:
                with self.subTest(platform=platform, command=command):
                    check(platform, command)

    def test_build_is_exactly_what_was_typed(self):
        values = {"ip": "203.0.113.9", "ly_do": "do quet cong"}
        (line,) = contents.build(block_ip(), "mikrotik", values)
        self.assertEqual(
            line.command,
            '/ip firewall address-list add list=EVE-Chan address=203.0.113.9 comment="do quet cong"',
        )
        self.assertEqual(
            line.undo, "/ip firewall address-list remove [find list=EVE-Chan address=203.0.113.9]"
        )

    def test_values_cannot_smuggle_commands(self):
        good = {"ip": "203.0.113.9", "ly_do": "x"}
        for key in good:
            for extra in ("'", '"', ";", "; /system reboot", "\n", "\n/system reboot", "\r", "\x00",
                          "|", "&", "$(a)", "`a`", "\\", "]", "[", "{ip}", "\u2028", "é", " "):  # fmt: skip
                with self.subTest(key=key, extra=extra):
                    with self.assertRaises(Refused):
                        contents.build(block_ip(), "mikrotik", good | {key: good[key] + extra})

    def test_value_that_becomes_an_option(self):
        """Tên dịch vụ không thành tuỳ chọn của lệnh, không trỏ được tới dịch vụ cấm."""
        content = block_ip(
            inputs=[{"key": "dv", "label": "Dịch vụ", "type": "service", "choices": []}],
            steps=[
                step(
                    platform="linux",
                    command="sudo -n systemctl restart {dv}",
                    undo="",
                    no_undo="Khởi động lại rồi thì không quay về được",
                )
            ],
        )
        self.assertEqual(contents.check(content), Level.CHANGE)
        self.assertEqual(len(contents.build(content, "linux", {"dv": "nginx"})), 1)
        for bad in ("--all", "-H", "ssh", "sshd.service", "reboot.target", "nginx mysql", "docker"):
            with self.subTest(bad=bad), self.assertRaises(Refused):
                contents.build(content, "linux", {"dv": bad})

    def test_every_choice_is_checked(self):
        field = {"key": "viec", "label": "Làm gì", "type": "choice"}
        good = block_ip(
            inputs=[field | {"choices": ["enable", "disable"]}],
            steps=[step(command="/interface {viec} ether5", undo="/interface enable ether5")],
        )
        self.assertEqual(contents.check(good), Level.CHANGE)
        self.assertEqual(
            contents.build(good, "mikrotik", {"viec": "disable"})[0].command,
            "/interface disable ether5",
        )
        bad = good | {"inputs": [field | {"choices": ["enable", "remove"]}]}
        self.refused(bad, "danh sách cho phép")

    def test_placeholder_cannot_stand_for_a_whole_command(self):
        for kind in ("note", "service", "port"):
            content = block_ip(
                inputs=[{"key": "x", "label": "x", "type": kind, "choices": []}],
                steps=[step(command="{x}", undo="")],
            )
            with self.subTest(kind=kind), self.assertRaises(contents.Problem):
                contents.check(content)

    def test_note_needs_quotes(self):
        self.refused(block_ip(steps=[step(command=ADD.replace('"', ""))]), "danh sách cho phép")

    def test_change_needs_undo_or_a_reason(self):
        self.refused(block_ip(steps=[step(undo="")]), "hoàn tác")
        self.refused(block_ip(steps=[step(no_undo="có rồi")]), "hoàn tác")
        self.refused(block_ip(steps=[step(undo="/system reboot")]), "Lệnh hoàn tác, Lệnh cấm")
        reads = read_only()
        reads["steps"][0]["undo"] = "/system resource print"
        self.refused(reads, "không cần hoàn tác")

    def test_too_many_changes(self):
        many = [step(title=f"Lần {n}") for n in range(contents.MAX_CHANGES + 1)]
        self.assertEqual(contents.check(block_ip(steps=many[:-1])), Level.CHANGE)
        self.refused(block_ip(steps=many), "Quá 50 thay đổi")

    def test_inputs(self):
        def field(**extra):
            return {"key": "ip", "label": "IP", "type": "ip", "choices": []} | extra

        for bad, message in (
            ([field(key="IP")], "Tên ô"),
            ([field(), field()], "cùng tên"),
            ([field(label="")], "câu hỏi"),
            ([field(type="la")], "Chọn kiểu"),
            ([field(type="choice", choices=["a"])], "2 tới 20"),
            ([field(type="choice", choices=["a", "b;c"])], "chỉ được gồm"),
            ([field(key="thua")], "Chưa bước nào dùng"),
        ):
            with self.subTest(message=message):
                self.refused(read_only(inputs=bad), message, "inputs")
        self.refused(block_ip(inputs=[]), "chưa khai báo")

    def test_secrets(self):
        self.refused(block_ip(summary="Mật khẩu admin: Hoa-Sen-88"), "mật khẩu", "name")
        self.refused(block_ip(steps=[step(title="Mật khẩu admin: Hoa-Sen-88")]), "mật khẩu")

    def test_expected_text(self):
        self.refused(block_ip(steps=[step(expect="has")]), "Ghi chữ cần tìm")
        content = block_ip(steps=[step(expect="has", value="{ip}")])
        contents.check(content)
        built = contents.build(content, "mikrotik", {"ip": "203.0.113.9", "ly_do": "x"})
        self.assertEqual(built[0].value, "203.0.113.9")

    def test_digest_changes_with_one_character(self):
        first = contents.digest(block_ip())
        self.assertEqual(first, contents.digest(block_ip()))
        self.assertNotEqual(first, contents.digest(block_ip(summary="Khi thấy IP lạ dò cổng.")))


class InputTests(SimpleTestCase):
    def test_good_values(self):
        for kind, value, expected in (
            ("ip", "10.0.0.1", "10.0.0.1"),
            ("ip", "2001:DB8::1", "2001:db8::1"),
            ("public-ip", "8.8.8.8", "8.8.8.8"),
            ("network", "10.0.0.0/24", "10.0.0.0/24"),
            ("vlan", "030", "30"),
            ("port", "GigabitEthernet 0/1", "GigabitEthernet 0/1"),
            ("account", "nguyen.van.a", "nguyen.van.a"),
        ):
            with self.subTest(kind=kind, value=value):
                self.assertEqual(clean(kind, value), expected)

    def test_bad_values(self):
        for kind, value in (
            ("ip", "10.0.0.256"),
            ("ip", "10.0.0.1/24"),
            ("ip", "127.0.0.1"),
            ("ip", "0.0.0.0"),
            ("ip", "fe80::1%eth0"),
            ("public-ip", "10.0.0.1"),
            ("public-ip", "100.64.0.1"),
            ("network", "10.0.0.1/24"),
            ("network", "0.0.0.0/0"),
            ("vlan", "0"),
            ("vlan", "4095"),
            ("vlan", "²"),
            ("port", "-a"),
            ("service", "a b"),
            ("account", "-Identity"),
            ("note", "có dấu"),
            ("note", ""),
            ("note", "a" * 81),
            ("choice", "c"),
        ):
            with self.subTest(kind=kind, value=value), self.assertRaises(BadValue):
                clean(kind, value, ["a", "b"])
