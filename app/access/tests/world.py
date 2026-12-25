"""Hai chi nhánh ANPHA, BRAVO, mỗi bên có đủ một dòng ở mọi bảng liên quan tới thiết bị, chi nhánh.

Mọi chữ của BRAVO đều có từ BRAVO, nên chỉ cần tìm từ đó là biết trang nào lọt dữ liệu sang bên kia.
Bảng thêm về sau tự có mặt ở đây vì danh sách lấy từ access/scope.py.
"""

from datetime import timedelta

from django.apps import apps
from django.utils import timezone

from access import scope
from brain import index
from brain.models import Entry
from inventory.models import Device, Site
from ipam.models import IpAddress, Subnet
from plans.models import Procedure
from playbooks.models import Playbook
from stock.models import Item

SIDES = ("ANPHA", "BRAVO")


class World:
    """row(tên bảng, chi nhánh) trả về dòng đã dựng."""

    def __init__(self, admin):
        self.admin, self.now, self.made = admin, timezone.now(), {}
        self.books = {}
        guide = Procedure.objects.create(name="Quy trình chung")
        self.guide = guide.versions.create(number=1, steps=[], author=admin)
        tables = {
            model._meta.db_table: model for model in apps.get_models(include_auto_created=True)
        }
        self.models = [tables[name] for name in scope.TABLES]
        for number, side in enumerate(SIDES, 1):
            self._start(side, number)
        for side in SIDES:
            for model in self.models:
                if model is Entry:
                    continue
                self.row(model._meta.db_table, side, model)

        index.sync()

    def _start(self, side, number):
        site = Site.objects.create(name=f"Chi nhánh {side}", code=side[:3], address=f"Phố {side}")
        kinds = (("FW", "firewall"), ("SW", "switch"), ("SV", "server"), ("NAS", "storage"))
        devices = [
            Device.objects.create(
                name=f"{code}-{side}",
                kind=kind,
                site=site,
                mgmt_ip=f"10.{number}.0.{place}",
                place=f"Phòng {side}",
            )
            for place, (code, kind) in enumerate(kinds, 1)
        ]
        self.made["inventory_site", side], self.made["inventory_device", side] = site, devices[0]
        self.made["inventory_device_2", side] = devices[1]
        net = Subnet.objects.create(site=site, network=f"10.{number}.0.0/24", name=f"Dải {side}")
        address = IpAddress.objects.create(
            subnet=net, address=f"10.{number}.0.50", name=f"may-{side}", device=devices[2]
        )
        self.made["ipam_subnet", side], self.made["ipam_ipaddress", side] = net, address
        book = Playbook.objects.create(name=f"Kịch bản chung {number}", number=1)
        self.books[side] = (
            book,
            book.versions.create(
                number=1,
                content={"name": book.name, "summary": "", "inputs": [], "steps": []},
            ),
        )

    def row(self, table, side, model=None):
        if (table, side) not in self.made:
            model = model or next(m for m in self.models if m._meta.db_table == table)
            fields = {
                field.name: self._value(field, side, model)
                for field in model._meta.concrete_fields
                if self._is_needed(field, model)
            } | self._extra(table, side)
            self.made[table, side] = model.objects.create(**fields)
        return self.made[table, side]

    @staticmethod
    def _is_needed(field, model):
        if field.name in ("device", "site", "incident", "range", "message"):
            names = {other.name for other in model._meta.concrete_fields}
            return field.name != "site" or "device" not in names
        if field.primary_key and not field.is_relation:
            return False
        return not (field.has_default() or field.null or (field.blank and not field.is_relation))

    def _value(self, field, side, model):
        if field.is_relation:
            return self._target(field, side)
        if field.choices:
            return field.choices[0][0]
        text = f"{side} {field.verbose_name}"
        match field.get_internal_type():
            case "DateTimeField":
                return self.now + timedelta(
                    hours=field.name in ("plan_end", "ends_at", "expires_at")
                )
            case "DateField":
                return (
                    self.now.date() + timedelta(days=9) if "on" in field.name else self.now.date()
                )
            case "GenericIPAddressField":
                return f"10.{SIDES.index(side) + 1}.0.99"
            case "JSONField":
                return []
            case "BooleanField":
                return False
            case "CharField" | "TextField":
                return text[: field.max_length or 200]
            case _:
                return 1

    def _target(self, field, side):
        table = field.related_model._meta.db_table
        if table == "accounts_user":
            return self.admin
        if table == "playbooks_playbook":
            return self.books[side][0]
        if table == "playbooks_playbookversion":
            return self.books[side][1]
        if table == "stock_item":
            return Item.objects.get_or_create(name="Dây mạng chung", unit="sợi")[0]
        if table == "inventory_device" and field.name == "b":
            return self.made["inventory_device_2", side]
        return self.row(table, side)

    def _extra(self, table, side):
        second = self.made["inventory_device_2", side]
        month = self.now.date().replace(day=1)
        found = {
            "reports_reportnote": {"month": month},
            "reports_reportmail": {"month": month},
            "work_task": {"version": self.guide},
            "wall_screen": {"number": 11 + SIDES.index(side), "title": f"Màn hình {side}"},
            "configs_configcopy": {"taken_at": self.now, "platform": "fortigate"},
            "stock_slip": {"device": second},
            "stock_handoverline": {"device": second, "quantity": 1},
            "shifts_handover": {"note": f"Dặn {side}", "received_at": self.now},
            "security_scanrange": {"network": f"10.{SIDES.index(side) + 1}.0.0/24"},
            "scans_scan": {"network": f"10.{SIDES.index(side) + 1}.0.0/24"},
        }.get(table, {})
        if table in ("diagram_zonerule", "diagram_openpolicy"):
            model = apps.get_model("diagram", "Zone")
            found["target"] = model.objects.create(
                site=self.made["inventory_site", side],
                name=f"Vùng {table} {side}",
                trust=model._meta.get_field("trust").choices[-1][0],
            )
        return found
