"""Hai chi nhánh: mở mọi trang bằng tài khoản của ANPHA, không được thấy chữ nào của BRAVO."""

import re
import traceback
from html import unescape
from io import BytesIO
from zipfile import ZipFile, is_zipfile

from django.db import connection
from django.urls import Resolver404, get_resolver, resolve

from access.catalog import ROLES
from access.needs import NEEDS, OWN
from access.tests.helpers import hire, role_of
from accounts.tests.helpers import AccountTestCase

from .world import World

LINK = re.compile(r'(?:href|hx-get|src)="(/[^"#]*)')
PLACE = re.compile(r"<(\w+):\w+>")
# Mở là đổi trạng thái đăng nhập nên không mở trong lúc quét.
SKIP = {"dang-xuat", "xac-minh-lai", "thong-bao"}
ASKS = ("tim?tim=10.2.0", "tim/nhanh?tim=10.2.0", "thiet-bi?tim=10.2.0", "ip?tim=may")


def name_of(path):
    try:
        return resolve(path.split("?")[0]).url_name
    except Resolver404:
        return ""


def text_of(response):
    body = response.getvalue()
    if is_zipfile(BytesIO(body)):
        with ZipFile(BytesIO(body)) as book:
            body = b"".join(map(book.read, book.namelist()))
    return body.decode(errors="replace")


class BranchCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.world = World(self.user)
        self.sign_in()

    def patterns(self):
        """Mọi trang cần đăng nhập: (tên, đường dẫn, có tham số không)."""
        for pattern in get_resolver().url_patterns:
            if pattern.name in {*NEEDS, *OWN} - SKIP:
                yield pattern.name, f"/{pattern.pattern}"

    def every_page(self):
        """Đi theo mọi link mà Super Admin thấy."""
        todo = [path for _, path in self.patterns() if "<" not in path]
        seen = {f"/{path}" for path in ASKS}
        while todo:
            path = todo.pop()
            if path in seen or name_of(path) in {"", *SKIP}:
                continue
            seen.add(path)
            response = self.client.get(path)
            self.assertNotEqual(response.status_code, 500, path)
            links = map(unescape, LINK.findall(text_of(response)))
            todo += [link for link in links if link not in seen and "?" not in link]
        # Trang chỉ mở từ JavaScript thì không có link, thử với mọi mã đang có.
        found = {name_of(path) for path in seen}
        ids = {row.pk for row in self.world.made.values() if isinstance(row.pk, int)}
        for name, path in self.patterns():
            if name not in found and PLACE.findall(path) == ["int"]:
                seen |= {PLACE.sub(str(pk), path) for pk in ids}
        return seen

    def member(self, name, role, side="ANPHA"):
        client = self.client_of(hire(name, role, self.world.row("inventory_site", side)))
        client.raise_request_exception = False
        return client

    def check(self, client, paths):
        """Không trang nào hỏng, không trang nào có chữ của BRAVO. Trả về {địa chỉ: mã}."""
        wrong, codes = [], {}
        for path in sorted(paths):
            response = client.get(path)
            codes[path] = response.status_code
            if response.status_code == 500:
                lines = traceback.format_exception(*response.exc_info)[-2:]
                wrong.append(f"{path} hỏng: {''.join(lines)[-600:]}")
            body = text_of(response)
            if (at := body.find("BRAVO")) >= 0:
                wrong.append(f"{path} lộ: {body[max(0, at - 80) : at + 30]!r}")
        self.assertEqual(wrong, [], "\n".join(wrong))
        return codes


class SeeingTests(BranchCase):
    def test_full_rights_in_one_branch_show_nothing_of_the_other(self):
        paths = self.every_page()
        self.assertGreater(len(paths), 400)
        codes = self.check(self.member("anpha", role_of(4)), paths)
        self.assertGreater(list(codes.values()).count(200), 200)
        for side, code in (("ANPHA", 200), ("BRAVO", 404)):
            row = self.world.row
            pages = (
                f"/thiet-bi/{row('inventory_device', side).pk}",
                f"/su-co/{row('alerts_incident', side).pk}",
                f"/cong-viec/{row('work_task', side).pk}",
                f"/bao-mat/{row('security_finding', side).pk}",
            )
            self.assertEqual([codes[page] for page in pages], [code] * len(pages), side)


class RoleTests(BranchCase):
    def test_every_built_in_role_can_open_what_it_sees(self):
        # Mỗi loại trang hai địa chỉ là đủ để biết trang có hỏng khi thiếu quyền không.
        groups = {}
        for path in sorted(self.every_page()):
            groups.setdefault(name_of(path), []).append(path)
        paths = [path for found in groups.values() for path in found[:2]]
        for code, *_ in ROLES:
            with self.subTest(code):
                self.check(self.member(code, code), paths)


class ChangingTests(BranchCase):
    def rows(self, side):
        with connection.cursor() as cursor:
            found = {}
            for (table, at), row in self.world.made.items():
                if at == side:
                    model = type(row)
                    cursor.execute(
                        f"SELECT t::text FROM {model._meta.db_table} t "  # noqa: S608
                        f"WHERE {model._meta.pk.column} = %s",
                        [row.pk],
                    )
                    found[table] = cursor.fetchone()
        return found

    def send_all(self, client):
        ids = {row.pk for (_, side), row in self.world.made.items() if side == "BRAVO"}
        wrong = []
        for _, path in self.patterns():
            kinds = PLACE.findall(path)
            if kinds not in (["int"], ["uuid"]):
                continue
            for pk in ids:
                if isinstance(pk, int) == (kinds == ["int"]):
                    response = client.post(PLACE.sub(str(pk), path))
                    if response.status_code == 500:
                        lines = traceback.format_exception(*response.exc_info)[-2:]
                        wrong.append(f"{path} {pk}: {''.join(lines)[-500:]}")
        self.assertEqual(wrong, [], "\n".join(wrong[:20]))

    def test_nothing_of_the_other_branch_changes(self):
        """Gửi lên mọi địa chỉ, kèm mọi mã của BRAVO, dữ liệu của BRAVO phải còn nguyên."""
        before = self.rows("BRAVO")
        self.send_all(self.member("anpha", role_of(4)))
        self.assertEqual(self.rows("BRAVO"), before)
        # Đối chứng: cùng cách gửi đó, người có quyền thì đổi được.
        self.client.raise_request_exception = False
        self.send_all(self.client)
        self.assertNotEqual(self.rows("BRAVO"), before)
