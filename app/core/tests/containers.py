"""Chạy bài thử bằng đúng tài khoản cơ sở dữ liệu, đúng bộ khoá của từng container.

Kiểm thử chạy một tiến trình bằng tài khoản quản trị, nên thiếu quyền chỉ lộ ra trên máy thật. Ở đây
bọc hàm vào của từng container: bài thử nào gọi tới thì đoạn đó chạy bằng tài khoản của nó,
thiếu quyền là bài thử hỏng, kể cả khi mã đã nuốt lỗi.
"""

from contextlib import contextmanager
from functools import wraps
from importlib import import_module

from django.apps import apps
from django.conf import settings
from django.db import DatabaseError, connection
from django.db.models.signals import post_migrate
from django.test import override_settings
from django.test.runner import DiscoverRunner
from psycopg.errors import InsufficientPrivilege

from accounts import seal
from assistant import client as ai
from core import dbroles

CHANNEL, SNMP, AGENT, GREENBONE = (
    "eve.channel-key",
    "eve.snmp-key",
    "eve.agent-key",
    "eve.greenbone-key",
)
# Khoá từng container nhận trong compose.yaml.
KEYS = {"eve_gui_tin": (CHANNEL,), "eve_canh_bao": (SNMP, AGENT, GREENBONE)}
ENTRIES = {
    "eve_gui_tin": (
        "delivery.loop:tick",
        "delivery.outbox:send_due",
        "delivery.heartbeat:beat",
        "reports.mail:send_waiting",
        "access.invites:send_waiting",
        "security.feeds:fetch_next",
    ),
    "eve_canh_bao": (
        "monitor.moving:run",
        "monitor.snmp:AuthFile.sync",
        "monitor.agent:CertificateFiles.sync",
        "monitor.targets:write",
        "alerts.engine:Engine.run",
        "expiry.ssl_dates:refresh_next",
        "scans.runner:tick",
        "internet.runner:tick",
        "directory.findings:tell_new",
        "assess.rescore:tick",
        "diagram.lldp:refresh_next",
        "monitor.watch:tick",
    ),
    "eve_theo_doi": (
        "journal.watch:collect",
        "journal.watch:answer_logins",
        "journal.watch:answer_edits",
        "journal.watch:listen",
        "journal.watch:tell_silent",
        "journal.watch:Watcher.tick",
    ),
    "eve_doc": (
        "configs.runner:plan_night",
        "configs.runner:drop_old",
        "configs.runner:Desk.take",
        "configs.runner:Desk.settle",
        "configs.runner:work",
        "configs.runner:Reader.tick",
        "rescue.build:tick",
        "rescue.build:Keeper.tick",
    ),
    "eve_tro_ly": (
        "assistant.runner:recover",
        "assistant.runner:tick",
        "chat.runner:recover",
        "chat.runner:tick",
    ),
    "eve_chep": ("rescue.copier:Copier.tick",),
    "eve_nen": (
        "work.photos:remove_expired",
        "plans.runner:run_due",
        "brain.index:sync",
        "brain.index:remove_expired",
        "backups.inbox:drop_old",
        "assistant.models:drop_old",
        "chat.models:drop_old",
        "scans.models:drop_old",
        "security.findings:reopen_expired",
        "security.patches:compare",
        "vault.reminder:plan_key_check",
        "core.jobs:run_due",
        "core.jobs:beat",
    ),
}


def environment(name):
    """Phần cấu hình khác nhau giữa các container."""
    if name in (None, "eve_app", "eve_cong") or settings.EVE_ROLE == settings.BACKGROUND:
        return override_settings()
    return override_settings(
        EVE_ROLE=settings.BACKGROUND,
        SEAL_KEYS={use: seal.derived(use).hex() for use in KEYS.get(name, ())},
        AI_KEY=ai.derived() if name == "eve_tro_ly" else "",
        CHAT_SECRET=settings.CHAT_SECRET if name == "eve_tro_ly" else "",
        SECRET_KEY="container nay khong co khoa",  # noqa: S106
    )


class _Now:
    name = None


def _switch(name):
    _Now.name = name
    connection.ensure_connection()
    # Con trỏ của psycopg, để bài thử giả CSDL hỏng không làm hỏng việc đổi tài khoản.
    with connection.connection.cursor() as cursor:
        cursor.execute(f"SET ROLE {name}" if name else "RESET ROLE")
        cursor.execute(f"SET search_path TO {dbroles.path_of(name) if name else 'public'}")


@contextmanager
def as_role(name):
    """Chạy đoạn bên trong bằng tài khoản cơ sở dữ liệu khác. None là tài khoản quản trị."""
    before = _Now.name
    with environment(name):
        _switch(name)
        try:
            yield
        finally:
            try:
                _switch(before)
            except DatabaseError:
                # Giao dịch đã hỏng. Lúc nó quay lại thì tài khoản cũng quay lại theo.
                _Now.name = before


@contextmanager
def inside(name):
    """Như as_role, thêm việc báo hỏng khi có câu lệnh bị từ chối vì thiếu quyền."""
    if _Now.name == name:
        yield
        return
    refused = []

    def watch(execute, sql, params, many, context):
        try:
            return execute(sql, params, many, context)
        except DatabaseError as error:
            if isinstance(error.__cause__, InsufficientPrivilege) and _Now.name == name:
                refused.append(f"{str(error).splitlines()[0]}: {str(sql)[:160]}")
            raise

    try:
        with as_role(name), connection.execute_wrapper(watch):
            yield
    finally:
        if refused:
            raise AssertionError(f"{name} thiếu quyền: {'; '.join(dict.fromkeys(refused))}")


def _wrapped(work, name):
    @wraps(work)
    def run(*args, **kwargs):
        with inside(name):
            return work(*args, **kwargs)

    return run


def _wrap_gate(call):
    @wraps(call)
    def run(self, request):
        if _Now.name not in (None, "eve_app"):
            return call(self, request)
        with inside("eve_cong" if request.path_info.startswith(self.PREFIX) else "eve_app"):
            return call(self, request)

    return run


def gate_thread():
    """Thay cho close_old_connections của connect/live.py. Nó được gọi đúng hai lần, trước rồi sau
    mỗi truy vấn của phiên kết nối, nên đủ để biết lúc nào phải dùng tài khoản của cong.
    """
    opened = []

    def toggle():
        if opened:
            opened.pop().__exit__(None, None, None)
        else:
            opened.append(inside("eve_cong"))
            opened[-1].__enter__()

    return toggle


def install():
    for name, places in ENTRIES.items():
        for place in places:
            module, path = place.split(":")
            owner = import_module(module)
            *outer, last = path.split(".")
            for part in outer:
                owner = getattr(owner, part)
            setattr(owner, last, _wrapped(getattr(owner, last), name))
    middleware = import_module("core.middleware").RoleMiddleware
    middleware.__call__ = _wrap_gate(middleware.__call__)


def give_rights(sender, **_):
    """Sau khi dựng xong bảng, trước khi chép cơ sở dữ liệu cho từng tiến trình."""
    if sender is not list(apps.get_app_configs())[-1]:
        return
    with connection.cursor() as cursor:
        for name in ("eve_backup", "eve_app", *dbroles.VARIABLES):
            cursor.execute(
                f"DO $$ BEGIN CREATE ROLE {name}; EXCEPTION "
                "WHEN duplicate_object OR unique_violation THEN NULL; END $$"
            )
            cursor.execute(f"ALTER ROLE {name} {dbroles.row_rule(name)}")
        cursor.execute("GRANT USAGE ON SCHEMA public TO eve_app")
        cursor.execute("GRANT ALL ON ALL TABLES IN SCHEMA public TO eve_app")
        cursor.execute("GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO eve_app")
        cursor.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_auditevent FROM eve_app")
    dbroles.apply(connection)


class Runner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        install()
        post_migrate.connect(give_rights, dispatch_uid="core.tests.containers")
