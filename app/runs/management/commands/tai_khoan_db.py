import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from psycopg import sql

from access import scope
from accounts import seal
from assistant.client import derived as ai_key
from core import dbroles
from eve.env import required


class Command(BaseCommand):
    help = (
        "Tạo tài khoản cơ sở dữ liệu cho từng container, đặt lại quyền. Container khoi-tao gọi "
        "hai lần: --go trước khi cập nhật cấu trúc bảng, không tham số sau khi cập nhật."
    )

    def add_arguments(self, parser):
        parser.add_argument("--go", action="store_true", help="Chỉ gỡ view che cột, luật giấu dòng")

    def handle(self, *args, go, **options):
        if go:
            with connection.cursor() as cursor:
                cursor.execute(dbroles.unveil())
                scope.close(cursor)
            return
        self._check_keys()
        self._make_roles()
        with transaction.atomic():
            dbroles.apply(connection)
        self.stdout.write(f"Đã đặt quyền cho {len(dbroles.VARIABLES)} tài khoản cơ sở dữ liệu.")

    def _check_keys(self):
        """Khoá của container nền lệch với khoá của web thì không mở được gì mà khó biết vì sao."""
        given = {use: key == seal.derived(use).hex() for use, key in settings.SEAL_KEYS.items()}
        if not all(given.values()) or settings.AI_KEY not in ("", ai_key()):
            raise CommandError("DJANGO_SECRET_KEY đã đổi. Chạy scripts/khoa-kho.sh tao rồi thử lại")

    def _make_roles(self):
        # Máy cài từ bản trước chưa có các tài khoản này, chỉ tài khoản quản trị mới tạo được.
        database = settings.DATABASES["default"]
        login = {"host": database["HOST"], "port": database["PORT"], "dbname": database["NAME"]}
        admin = {"user": "postgres", "password": required("DB_SUPERUSER_PASSWORD")}
        name = sql.Identifier(database["NAME"])
        with psycopg.connect(**login, **admin) as link:
            # Backup phải chép được mọi dòng.
            link.execute("ALTER ROLE eve_backup BYPASSRLS")
            for account, variable in dbroles.VARIABLES.items():
                role, password = sql.Identifier(account), sql.Literal(required(variable))
                found = link.execute("SELECT FROM pg_roles WHERE rolname = %s", [account])
                if found.fetchone() is None:
                    link.execute(sql.SQL("CREATE ROLE {}").format(role))
                link.execute(
                    sql.SQL("ALTER ROLE {} LOGIN PASSWORD {} {}").format(
                        role, password, sql.SQL(dbroles.row_rule(account))
                    )
                )
                link.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(name, role))
                link.execute(
                    sql.SQL("ALTER ROLE {} IN DATABASE {} SET search_path = {}").format(
                        role, name, sql.SQL(dbroles.path_of(account))
                    )
                )
