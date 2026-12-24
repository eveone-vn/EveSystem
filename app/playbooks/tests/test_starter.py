from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from playbooks import content as contents
from playbooks import starter
from playbooks.models import Playbook
from playbooks.rules import Level, Platform


class StarterTests(TestCase):
    def test_all_wait_for_approval_with_the_right_level(self):
        self.assertEqual(len(starter.install()), len(starter.STARTERS))
        levels = {p.starter: p.latest.level for p in Playbook.objects.all()}
        reads = {code for code, level in levels.items() if level == Level.READ}
        self.assertEqual(reads, {"suc-khoe", "mat-mang"})
        for playbook in Playbook.objects.all():
            self.assertIn("chưa được duyệt", playbook.latest.refusal())
        self.assertEqual(starter.install(), [])

    def test_health_and_diagnosis_cover_every_brand(self):
        for code in ("suc-khoe", "mat-mang"):
            self.assertEqual(
                set(contents.platforms(starter.STARTERS[code])), set(Platform) - {Platform.AD}
            )

    def test_new_version_only_replaces_what_nobody_edited(self):
        starter.install()
        user = User.objects.create(username="trung")
        mine, theirs = (Playbook.objects.get(starter=code) for code in ("suc-khoe", "mat-mang"))
        old = {"name": "Cũ", "summary": "", "inputs": [], "steps": starter.HEALTH["steps"][:1]}
        for playbook, author in ((mine, user), (theirs, None)):
            version = playbook.save_version(old | {"name": playbook.name}, Level.READ, author)
            version.approved_by, version.approved_at = user, timezone.now()
            version.save()
        self.assertEqual(starter.install(), [theirs])
        theirs.refresh_from_db()
        self.assertEqual((theirs.number, theirs.latest.approved_at), (3, None))

    def test_name_already_used(self):
        Playbook.objects.create(name="chặn một ip")
        starter.install()
        self.assertEqual(Playbook.objects.get(starter="chan-ip").name, "Chặn một IP (có sẵn)")

    def test_every_change_is_undone_by_the_opposite_command(self):
        """Hoàn tác phải làm trên đúng mục mà lệnh đã đổi, chỉ khác phần trả về."""
        values = {
            "ip": "203.0.113.9",
            "ly_do": "do quet",
            "cong": "ether5",
            "mo_ta": "moi",
            "mo_ta_cu": "cu",
            "dich_vu": "nginx",
        }
        found = {}
        for code in ("chan-ip", "tat-cong", "bat-cong", "doi-mo-ta", "dat-mo-ta"):
            lines = contents.build(starter.STARTERS[code], Platform.MIKROTIK, values)
            (line,) = [line for line in lines if line.level == Level.CHANGE]
            found[code] = (line.command, line.undo)
        self.assertEqual(
            found["tat-cong"], ("/interface disable ether5", "/interface enable ether5")
        )
        self.assertEqual(found["bat-cong"], found["tat-cong"][::-1])
        self.assertEqual(
            found["doi-mo-ta"],
            ('/interface set ether5 comment="moi"', '/interface set ether5 comment="cu"'),
        )
        self.assertEqual(found["dat-mo-ta"][1], '/interface set ether5 comment=""')
        self.assertEqual(
            found["chan-ip"][1],
            "/ip firewall address-list remove [find list=EVE-Chan address=203.0.113.9]",
        )
