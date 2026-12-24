from django.test import SimpleTestCase

from connect.models import DeviceAccount
from rescue.copier import Drive
from rescue.models import Place, Rescue
from runs import seal
from vault import filekey
from vault.client import MOUNT
from vault.setup import POLICIES


def _allows(rule, path):
    """Theo cách OpenBao so đường dẫn: + là một đoạn, * ở cuối là mọi thứ phía sau."""
    if is_open := rule.endswith("*"):
        rule = rule[:-1]
    wanted, parts = rule.split("/"), path.split("/")
    if len(parts) < len(wanted) or (not is_open and len(parts) != len(wanted)):
        return False
    *firsts, last = wanted
    if not all(want in ("+", part) for want, part in zip(firsts, parts, strict=False)):
        return False
    part = parts[len(firsts)]
    return part.startswith(last) if is_open else last in ("+", part)


def readers(path):
    """Những container đọc được mục này trong kho."""
    found = set()
    for role, policy in POLICIES.items():
        for line in policy.strip().splitlines():
            rule = line.split('"')[1]
            if '"read"' in line and _allows(rule, f"{MOUNT}/data/{path}"):
                found.add(role)
    return found


class PolicyTests(SimpleTestCase):
    def test_who_reads_what(self):
        admin, read = DeviceAccount.Purpose.ADMIN, DeviceAccount.Purpose.READ
        for path, roles in (
            (f"thiet-bi/7/{admin}/password", {"cong"}),
            (f"thiet-bi/7/{read}/password", {"cong", "doc", "chay"}),
            ("snmp/7/auth", {"cong", "canh-bao"}),
            (filekey.KEY_PATH, {"cong", "doc"}),
            (seal.KEY_PATH, {"cong", "chay"}),
            (Rescue.PASSWORD, {"doc"}),
            (Place(kind="nas").secret_path, {"chep-nas"}),
            (Place(kind="drive").secret_path, {"chep-drive"}),
            (Drive.TOKEN, {"chep-drive"}),
            # Mục thêm sau này thì chưa ai đọc được, phải mở quyền riêng cho nơi cần.
            ("he-thong/muc-moi", set()),
        ):
            with self.subTest(path):
                self.assertEqual(readers(path), roles)
