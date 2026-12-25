import re
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.test import SimpleTestCase
from django.urls import get_resolver

from access import scope
from access.catalog import GROUPS, PARTS, RISKS, ROLES, TASKS
from access.needs import ALSO, EXPORTS, NEEDS, OPEN, OWN, SUPER
from access.views import PAGES

TEMPLATES = Path(settings.BASE_DIR) / "templates"


class NeedsTests(SimpleTestCase):
    def test_every_address_says_what_it_needs(self):
        """Thêm địa chỉ mà quên khai quyền thì trượt ở đây. Quên thật thì cũng không ai mở được."""
        named = {pattern.name for pattern in get_resolver().url_patterns}
        self.assertNotIn(None, named)
        declared = [*NEEDS, *OPEN, *OWN, *SUPER]
        self.assertEqual(sorted(set(declared)), sorted(declared), "khai hai lần")
        self.assertEqual(named - set(declared), set(), "chưa khai")
        self.assertEqual(set(declared) - named, set(), "không còn địa chỉ này")
        self.assertLessEqual({*ALSO, *EXPORTS}, set(NEEDS))
        self.assertLessEqual({*PAGES, *PAGES.values()}, set(NEEDS))

    def test_templates_ask_for_real_rights(self):
        for path in TEMPLATES.rglob("*.html"):
            for name in re.findall(r"\bcan\.(\w+)", path.read_text()):
                is_part = name[:2] in PARTS and re.fullmatch("[1-4]", name[2:])
                self.assertTrue(name == "super" or name in RISKS or is_part, f"{path}: {name}")

    def test_the_catalog_is_whole(self):
        self.assertEqual(len(PARTS), sum(len(parts) for _, parts in GROUPS))
        for _, _, _, levels, risks in ROLES:
            self.assertEqual((set(levels), set(risks)), (set(PARTS), set(RISKS)))
        for _, codes in TASKS:
            self.assertLessEqual(set(codes.split()), set(PARTS))


class TablesTests(SimpleTestCase):
    def test_every_table_about_a_device_or_a_site_is_hidden_by_branch(self):
        """Bảng mới có trỏ tới thiết bị, chi nhánh thì phải khai ở access/scope.py."""
        known = {"inventory_device", "inventory_site"}
        while True:
            more = {
                model._meta.db_table
                for model in apps.get_models(include_auto_created=True)
                for field in model._meta.concrete_fields
                if field.is_relation and field.related_model._meta.db_table in known
            }
            if more <= known:
                break
            known |= more
        declared = {*scope.TABLES, *scope.OPEN}
        self.assertEqual(known - declared, set())
        tables = {model._meta.db_table for model in apps.get_models(include_auto_created=True)}
        self.assertEqual(declared - tables, set())
