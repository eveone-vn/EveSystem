from django.test import SimpleTestCase

from configs.devices import Platform
from rollback.reverse import build

ROS = """# 2026-12-24 by RouterOS 7.24.8
/interface ethernet
set [ find default-name=ether1 ] comment=WAN
/ip address
add address=10.0.0.1/24 interface=ether2 network=10.0.0.0
/ip firewall filter
add action=accept chain=input comment=A src-address=1.1.1.1
add action=drop chain=input comment=B
/system identity
set name=RT-CU
"""
IOS = """hostname SW1
!
interface Vlan10
 ip address 10.0.10.1 255.255.255.0
!
interface GigabitEthernet1/0/1
 description PC
 switchport access vlan 10
!
"""
FORTI = """config system global
    set hostname "FW1"
end
config firewall address
    edit "LAN"
        set subnet 10.0.0.0 255.255.255.0
    next
end
config firewall policy
    edit 1
        set name "ra-ngoai"
        set srcaddr "LAN"
    next
end
"""


class MikrotikTests(SimpleTestCase):
    def back(self, after):
        return build(Platform.MIKROTIK, ROS, after)

    def test_added_line_is_removed(self):
        rule = "add action=accept chain=input comment=B2 src-address=2.2.2.2\n"
        plan = self.back(ROS.replace("/system identity", rule + "/system identity"))
        self.assertEqual(
            plan.commands,
            [
                "/ip firewall filter remove [find action=accept chain=input comment=B2 "
                "src-address=2.2.2.2]"
            ],
        )

    def test_removed_rule_goes_back_to_its_place(self):
        plan = self.back(
            ROS.replace("add action=accept chain=input comment=A src-address=1.1.1.1\n", "")
        )
        self.assertEqual(
            plan.commands,
            [
                "/ip firewall filter add action=accept chain=input comment=A src-address=1.1.1.1"
                " place-before=[find action=drop chain=input comment=B]"
            ],
        )

    def test_changed_value_is_set_back(self):
        plan = self.back(ROS.replace("RT-CU", '"RT MOI"').replace("comment=WAN", "comment=ISP"))
        self.assertEqual(
            plan.commands,
            [
                "/interface ethernet set [ find default-name=ether1 ] comment=WAN",
                "/system identity set name=RT-CU",
            ],
        )

    def test_unknown_default_is_a_note_not_a_guess(self):
        plan = self.back(ROS + "/ip dns\nset allow-remote-requests=yes\n")
        self.assertEqual(plan.commands, [])
        self.assertIn("allow-remote-requests", plan.notes[0])

    def test_new_order_is_a_note(self):
        first, second = [line for line in ROS.splitlines() if "chain=input" in line]
        plan = self.back(ROS.replace(f"{first}\n{second}", f"{second}\n{first}"))
        self.assertEqual((plan.commands, len(plan.notes)), ([], 1))

    def test_same_text_needs_nothing(self):
        self.assertEqual(self.back(ROS.replace("12-24", "12-25")).commands, [])


class SwitchTests(SimpleTestCase):
    def test_lines_are_negated_inside_their_block(self):
        after = IOS.replace("vlan 10", "vlan 30").replace("SW1", "SW9")
        after += "interface Vlan30\n ip address 10.0.30.1 255.255.255.0\n"
        plan = build(Platform.CISCO_IOS, IOS, after)
        self.assertEqual(
            plan.commands,
            [
                "configure terminal\nno interface Vlan30\nno hostname SW9\nhostname SW1\n"
                "interface GigabitEthernet1/0/1\n no switchport access vlan 30\n"
                " switchport access vlan 10\nend",
                "write memory",
            ],
        )

    def test_no_line_is_not_negated_twice(self):
        before = "interface Gi1\n no shutdown\n"
        plan = build(Platform.RUIJIE, before, "interface Gi1\n shutdown\n")
        self.assertIn("\ninterface Gi1\n no shutdown\nend", plan.commands[0])

    def test_removed_block_is_written_whole(self):
        plan = build(Platform.ARUBA_CX, IOS, "hostname SW1\n")
        self.assertIn("interface Vlan10\n ip address 10.0.10.1 255.255.255.0\n", plan.text)


class FortigateTests(SimpleTestCase):
    def test_changes_go_back(self):
        after = FORTI.replace('"FW1"', '"FW2"').replace(
            "    next\nend\nconfig firewall policy",
            '    next\n    edit "MOI"\n        set subnet 10.9.0.0 255.255.0.0\n    next\nend\n'
            "config firewall policy",
        )
        after = after.replace('set srcaddr "LAN"', 'set srcaddr "MOI"\n        set logtraffic all')
        plan = build(Platform.FORTIGATE, FORTI, after)
        self.assertEqual(
            plan.commands,
            [
                "config firewall policy\n    edit 1\n        unset logtraffic\n"
                '        set srcaddr "LAN"\n    next\nend',
                'config firewall address\n    delete "MOI"\nend',
                'config system global\n    set hostname "FW1"\nend',
            ],
        )

    def test_encrypted_password_is_not_a_change(self):
        text = 'config system admin\n    edit "eve"\n        set password ENC {}\n    next\nend\n'
        plan = build(Platform.FORTIGATE, text.format("AAA="), text.format("BBB="))
        self.assertEqual(plan.commands, [])

    def test_removed_policy_comes_back_with_a_note(self):
        after = FORTI[: FORTI.index("config firewall policy")] + "config firewall policy\nend\n"
        plan = build(Platform.FORTIGATE, FORTI, after)
        self.assertIn('edit 1\n        set name "ra-ngoai"', plan.text)
        self.assertEqual(len(plan.notes), 1)

    def test_windows_has_no_reverse(self):
        self.assertIsNone(build(Platform.WINDOWS, "a", "b"))
