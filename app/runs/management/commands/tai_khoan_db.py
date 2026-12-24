import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from psycopg import sql

from eve.env import required
from runs import roles


class Command(BaseCommand):
    help = "Tạo tài khoản cơ sở dữ liệu cho bộ chạy lệnh, đặt lại quyền. Container khoi-tao gọi."

    def handle(self, *args, **options):
        # Máy cài từ bản trước chưa có tài khoản này, chỉ tài khoản quản trị mới tạo được.
        database = settings.DATABASES["default"]
        login = {"host": database["HOST"], "port": database["PORT"], "dbname": database["NAME"]}
        role, name = sql.Identifier(roles.RUNNER), sql.Identifier(database["NAME"])
        password = sql.Literal(required("DB_RUN_PASSWORD"))
        admin = {"user": "postgres", "password": required("DB_SUPERUSER_PASSWORD")}
        with psycopg.connect(**login, **admin) as link:
            found = link.execute("SELECT FROM pg_roles WHERE rolname = %s", [roles.RUNNER])
            if found.fetchone() is None:
                link.execute(sql.SQL("CREATE ROLE {} LOGIN").format(role))
            link.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(role, password))
            link.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(name, role))
        with transaction.atomic(), connection.cursor() as cursor:
            for statement in roles.grants():
                cursor.execute(statement)
        self.stdout.write("Đã đặt quyền cho bộ chạy lệnh.")
