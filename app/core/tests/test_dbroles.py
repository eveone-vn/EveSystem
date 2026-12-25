"""Quyền của từng container trong cơ sở dữ liệu, khoá mà nó giữ."""

from django.apps import apps
from django.contrib.sessions.models import Session
from django.db import DatabaseError, connection, transaction
from django.db.models.signals import post_save

from accounts.models import AppDevice, User
from accounts.seal import NoKey
from accounts.tests.helpers import AccountTestCase
from alerts import receivers
from alerts.models import Message
from core import dbroles
from core.tests.containers import as_role, inside
from delivery.models import CHANNEL_KEY, Delivery, DeliverySettings
from runs import grants
from runs.roles import RUNNER


def dispatched():
    return [receiver[:2] for receiver in post_save.receivers if isinstance(receiver[0][0], str)]


BACKGROUND = [name for name in dbroles.VARIABLES if name != "eve_cong"]


class DatabaseRoleTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def refuses(self, name, statement):
        with self.subTest(name=name, statement=statement), as_role(name):
            with self.assertRaisesMessage(DatabaseError, "permission denied"), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(statement)

    def test_background_containers_cannot_take_over_an_account(self):
        for name in BACKGROUND:
            self.refuses(name, "SELECT 1 FROM otp_totp_totpdevice")
            self.refuses(name, "SELECT 1 FROM otp_static_statictoken")
            self.refuses(name, "SELECT password FROM public.accounts_user")
            self.refuses(name, "SELECT session_key FROM public.django_session")
            for change in (
                "UPDATE public.accounts_user SET is_superuser = true",
                "INSERT INTO public.accounts_user (username) VALUES ('la')",
                "INSERT INTO public.django_session VALUES ('la', '', now())",
                "UPDATE public.django_session SET session_data = ''",
                "UPDATE audit_auditevent SET summary = ''",
            ):
                self.refuses(name, change)
            with self.subTest(name=name), inside(name):
                self.assertEqual({user.password for user in User.objects.all()}, {""})

    def test_whoever_writes_an_audited_table_can_also_write_the_audit_trail(self):
        tracked = {
            model._meta.db_table
            for model in apps.get_models()
            if any(key[0][0] == f"audit:{model._meta.label}" for key in dispatched())
        }
        self.assertGreater(len(tracked), 30)
        for name, role in dbroles.ROLES.items():
            writes = {table for table in (*role.adds, *role.drops) if table in tracked}
            writes |= {table for table, what in role.changes.items() if what == dbroles.ALL}
            if writes & tracked:
                with self.subTest(name=name, tables=writes & tracked):
                    self.assertIn("audit_auditevent", role.adds)

    def test_gate_checks_sign_ins_but_cannot_make_one(self):
        for change in (
            "UPDATE accounts_user SET password = 'la'",
            "INSERT INTO django_session VALUES ('la', '', now())",
            "UPDATE otp_totp_totpdevice SET key = 'la'",
            "INSERT INTO otp_totp_totpdevice (user_id) VALUES (1)",
            "SELECT 1 FROM otp_static_statictoken",
            "SELECT 1 FROM chat_turn",
        ):
            self.refuses("eve_cong", change)

    def test_runner_sees_only_marks_of_live_sessions(self):
        key = self.client.session.session_key
        with inside(RUNNER):
            row = Session.objects.get()
            self.assertEqual((row.session_key, row.session_data), (grants.mark_of(key), ""))

    def test_tables_of_accounts_are_closed_even_when_added_later(self):
        with connection.cursor() as cursor:
            names = connection.introspection.table_names(cursor)
        private = [name for name in names if name.startswith(dbroles.PRIVATE)]
        self.assertGreater(len(private), 20)
        for name, role in dbroles.ROLES.items():
            for table in private:
                cursor = connection.cursor()
                cursor.execute(
                    "SELECT has_table_privilege(%s, %s, 'SELECT')", [name, f"public.{table}"]
                )
                self.assertEqual(cursor.fetchone()[0], table in role.more, f"{name}, {table}")

    def test_every_container_that_warns_can_queue_the_message(self):
        setup = DeliverySettings.load()
        setup.mail_to, setup.mail_user = "it@congty.example", "eve@congty.example"
        setup.set_secret("mail", "mat-khau-ung-dung")
        setup.save()
        names = [name for name, role in dbroles.ROLES.items() if "alerts_message" in role.adds]
        self.assertEqual(len(names), 5)
        for count, name in enumerate(names, 1):
            with inside(name):
                receivers.on_copy_failed("NAS", "hết chỗ")
            self.assertEqual((Message.objects.count(), Delivery.objects.count()), (count, count))

    def test_container_opens_only_its_own_kind_of_secret(self):
        setup = DeliverySettings.load()
        setup.set_secret("telegram", "token")
        for name in dbroles.ROLES:
            if name in ("eve_cong", "eve_gui_tin"):
                continue
            with self.subTest(name=name), as_role(name):
                self.assertTrue(setup.has_secret("telegram"))
                self.assertRaisesMessage(NoKey, CHANNEL_KEY, setup.secret, "telegram")
        device = AppDevice(user=self.user, key=self.device.key)
        with as_role("eve_gui_tin"):
            self.assertEqual(setup.secret("telegram"), "token")
            self.assertRaises(NoKey, lambda: device.bin_key)
