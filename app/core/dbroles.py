"""Mỗi container một tài khoản cơ sở dữ liệu, chỉ đủ quyền cho việc của nó.

khoi-tao đặt lại toàn bộ mỗi lần cập nhật, nên sửa quyền là sửa ở đây rồi chạy lại khoi-tao.
Quyền ghi luôn liệt kê từng bảng. Container có việc hẹp thì quyền đọc cũng liệt kê, container phải
đọc rộng thì được đọc mọi bảng trừ các bảng tài khoản, phiên đăng nhập, MFA, trò chuyện.

eve_app (web) và eve_run (chay-lenh) nằm ở runs/roles.py vì ràng buộc lẫn nhau.
Dữ liệu của chi nhánh khác được giấu bằng row level security, xem access/scope.py.
"""

from dataclasses import dataclass, field

from access import scope
from runs import roles as run_roles

# Schema chỉ chứa view che cột nhạy cảm. Tài khoản của container nền tìm bảng ở đây trước, nên
# truy vấn của Django tới accounts_user tự đi qua view, không phải sửa chỗ nào trong mã.
VEIL = "nen"
# Riêng bộ chạy lệnh thấy thêm phiên đăng nhập, chỉ dạng mã băm.
VEIL_RUN = "nen_chay"
USERS = "accounts_user"
SESSIONS = "django_session"

# Container nền không đọc được bảng nào có tên bắt đầu như sau, kể cả bảng thêm về sau.
PRIVATE = ("accounts_", "auth_", "axes_", "chat_", "django_", "otp_", "robot_", "wall_")
WIDE = None

ALL = "*"
# Khoá dòng (SELECT FOR UPDATE) đòi quyền sửa ít nhất một cột, nên chỉ cho cột mã.
LOCK = "id"
# Lưu một dòng của các bảng này thì Second Brain cập nhật chỉ mục ngay trong cùng giao dịch.
BRAIN = "brain_entry"


@dataclass(frozen=True)
class Role:
    """reads: danh sách bảng, WIDE là mọi bảng trừ PRIVATE. changes: bảng, các cột được sửa."""

    variable: str
    adds: tuple = ()
    changes: dict = field(default_factory=dict)
    drops: tuple = ()
    reads: tuple | None = WIDE
    more: tuple = ()
    # Chỉ đọc vài cột của bảng: {bảng: các cột}.
    peeks: dict = field(default_factory=dict)
    # Nhìn tài khoản người dùng qua view đã che mật khẩu băm.
    is_veiled: bool = True


JOB = {"core_jobrun": ALL}
# Xếp một tin vào hàng đợi của gui-tin, xem alerts/receivers.py.
TELL = ("alerts_message", "delivery_delivery")
ROLES = {
    # Cổng kết nối. Kiểm tra phiên đăng nhập, mã MFA nên phải đọc được các bảng đó, nhưng không tạo
    # được phiên mới, không đổi được mật khẩu, quyền, khoá MFA của ai.
    "eve_cong": Role(
        "DB_CONG_PASSWORD",
        adds=(
            *TELL,
            "audit_auditevent",
            "axes_accessattempt",
            BRAIN,
            "changes_change",
            "changes_change_devices",
            "configs_configcopy",
            "configs_configrun",
            "configs_configtext",
            "configs_restorefile",
            "connect_hostkey",
            "directory_check",
            "hardening_check",
            "ipam_arpseen",
            "journal_entry",
            "monitor_dhcppool",
            "rollback_rollback",
            "runs_grant",
            "runs_grant_devices",
            "runs_proof",
            "runs_run",
            "runs_target",
            "security_finding",
            "security_findingevent",
        ),
        changes={
            "access_ask": "used_at",
            "accounts_passkey": "sign_count, is_synced, last_used_at",
            "axes_accessattempt": ALL,
            BRAIN: ALL,
            "changes_change": ALL,
            "configs_configcopy": "last_seen, change_id",
            "configs_configrun": ALL,
            "configs_configtext": ALL,
            "configs_restorefile": ALL,
            "connect_deviceaccount": "is_lost",
            "connect_hostkey": "refused, refused_at",
            "connect_session": "started_at, entered_at, ended_at, end_reason, has_recording",
            SESSIONS: "session_data, expire_date",
            "hardening_check": ALL,
            "inventory_device": LOCK,
            "journal_entry": ALL,
            "journal_seen": "entry_id",
            "monitor_dhcppool": ALL,
            "otp_totp_totpdevice": "last_t, drift, last_used_at, throttling_failure_count, "
            "throttling_failure_timestamp",
            "runs_grant": "signature, token",
            "runs_run": "signature, token",
            "security_finding": ALL,
        },
        drops=(BRAIN, "configs_configtext", "monitor_dhcppool"),
        more=(
            USERS,
            "accounts_avatar",
            "accounts_knownplace",
            "accounts_look",
            "accounts_passkey",
            "axes_accessattempt",
            SESSIONS,
            "otp_static_staticdevice",
            "otp_totp_totpdevice",
            "robot_choice",
        ),
        is_veiled=False,
    ),
    "eve_doc": Role(
        "DB_DOC_PASSWORD",
        adds=(
            *TELL,
            BRAIN,
            "configs_configcopy",
            "configs_configrun",
            "configs_configtext",
            "configs_restorefile",
            "hardening_check",
            "ipam_arpseen",
            "journal_entry",
            "monitor_dhcppool",
            "rescue_archive",
            "rescue_rescue",
            "security_finding",
            "security_findingevent",
        ),
        changes={
            BRAIN: ALL,
            "configs_configcopy": ALL,
            "configs_configrun": ALL,
            "configs_configtext": ALL,
            "configs_restorefile": ALL,
            "connect_deviceaccount": "is_lost",
            "connect_hostkey": "refused, refused_at",
            "hardening_check": ALL,
            "inventory_device": LOCK,
            "ipam_arpseen": ALL,
            "journal_entry": ALL,
            "journal_seen": "entry_id",
            "monitor_dhcppool": ALL,
            "rescue_archive": ALL,
            "rescue_rescue": "error",
            # Bản cấu hình hết hạn bị xoá thì các dòng trỏ tới nó phải gỡ liên kết.
            "rollback_rollback": "copy_id, before_id, after_id",
            "runs_target": "before_id, after_id",
            "security_finding": ALL,
        },
        drops=(
            BRAIN,
            "configs_configcopy",
            "configs_configrun",
            "configs_configtext",
            "configs_restorefile",
            "ipam_arpseen",
            "monitor_dhcppool",
            "rescue_archive",
        ),
    ),
    "eve_theo_doi": Role(
        "DB_THEO_DOI_PASSWORD",
        reads=(
            "alerts_alertsettings",
            "alerts_message",
            "changes_change",
            "configs_configcopy",
            "configs_configrun",
            "connect_deviceaccount",
            "connect_session",
            "delivery_deliverysettings",
            "inventory_device",
            "ipam_ipaddress",
            "journal_alarm",
            "journal_ear",
            "journal_entry",
            "journal_mark",
            "journal_seen",
            "playbooks_playbook",
            "playbooks_playbookversion",
            "rollback_rollback",
            "runs_run",
            "runs_target",
            "work_task",
        ),
        # Địa chỉ nào từng đăng nhập EveSystem, không cần biết của ai.
        peeks={"accounts_knownplace": "ip, seen_at"},
        adds=(
            *TELL,
            "configs_configrun",
            "journal_alarm",
            "journal_ear",
            "journal_entry",
            "journal_mark",
            "journal_seen",
        ),
        changes={
            "inventory_device": LOCK,
            "journal_alarm": ALL,
            "journal_ear": ALL,
            "journal_entry": ALL,
            "journal_mark": ALL,
            "journal_seen": ALL,
        },
        drops=("journal_seen",),
    ),
    # Hai container chép ra ngoài dùng chung một tài khoản, mỗi bên chỉ đụng tới dòng của mình.
    "eve_chep": Role(
        "DB_CHEP_PASSWORD",
        reads=("delivery_deliverysettings", "rescue_archive", "rescue_place", "rescue_trip"),
        adds=("audit_auditevent", *TELL, "rescue_place", "rescue_trip"),
        changes={"rescue_place": ALL, "rescue_trip": ALL},
        drops=("rescue_trip",),
    ),
    "eve_nen": Role(
        "DB_NEN_PASSWORD",
        adds=(
            "audit_auditevent",
            BRAIN,
            "core_jobrun",
            "plans_plan",
            "plans_procedure",
            "plans_procedureversion",
            "security_finding",
            "security_findingevent",
            "work_task",
            "work_taskstep",
        ),
        changes=JOB
        | {
            BRAIN: ALL,
            "chat_chat": "deleted_at, deleted_by_id",
            "plans_plan": ALL,
            "security_finding": ALL,
            "security_scanrange": "consent_id",
            "work_task": ALL,
        },
        drops=(
            "assistant_ask",
            "backups_backupresult",
            "brain_document",
            BRAIN,
            "brain_notforai",
            "brain_page",
            "brain_pageversion",
            "chat_attachment",
            "chat_chat",
            "chat_folder",
            "chat_hint",
            "chat_seen",
            "chat_step",
            "chat_turn",
            SESSIONS,
            "inventory_importdraft",
            "scans_scan",
            "scans_scanhost",
            "work_photo",
        ),
        more=(
            "chat_attachment",
            "chat_chat",
            "chat_folder",
            "chat_hint",
            "chat_seen",
            "chat_step",
            "chat_turn",
        ),
    ),
    "eve_canh_bao": Role(
        "DB_CANH_BAO_PASSWORD",
        adds=(
            "alerts_incident",
            "alerts_incidentevent",
            "alerts_message",
            "alerts_message_incidents",
            "assess_score",
            "audit_auditevent",
            BRAIN,
            "core_jobrun",
            "delivery_delivery",
            "diagram_lldpread",
            "diagram_neighbour",
            "internet_netsettings",
            "internet_speedtest",
            "monitor_agentauthority",
            "scans_scan",
            "scans_scanhost",
            "security_finding",
            "security_findingevent",
            "work_task",
        ),
        changes=JOB
        | {
            "alerts_incident": ALL,
            "alerts_message": ALL,
            "assess_score": ALL,
            BRAIN: ALL,
            "diagram_lldpread": ALL,
            "diagram_neighbour": ALL,
            "directory_check": "is_told",
            "expiry_expiry": "expires_on, checked_at, check_problem",
            "internet_netsettings": "servers, listed_at",
            "internet_speedtest": ALL,
            "monitor_agentauthority": ALL,
            "monitor_snmpaccount": "is_lost, sealed_community, sealed_auth, sealed_priv, "
            "community_at, auth_at, priv_at",
            "scans_greenbone": "asked_at, checked_at, error, feed",
            "scans_scan": ALL,
            "scans_scanhost": ALL,
            "security_finding": ALL,
        },
        drops=(
            "alerts_message",
            "alerts_message_incidents",
            BRAIN,
            "delivery_delivery",
            "diagram_neighbour",
        ),
    ),
    "eve_gui_tin": Role(
        "DB_GUI_TIN_PASSWORD",
        reads=(
            "access_invite",
            "alerts_incident",
            "alerts_message",
            "alerts_message_incidents",
            "core_jobrun",
            "delivery_channelrequest",
            "delivery_channelstate",
            "delivery_delivery",
            "delivery_deliverysettings",
            "inventory_site",
            "reports_reportmail",
            "security_feed",
        ),
        adds=(
            "alerts_incidentevent",
            "audit_auditevent",
            "core_jobrun",
            "delivery_channelstate",
            "security_feed",
        ),
        changes=JOB
        | {
            "access_invite": "sealed_text, is_taken, sent_at, error",
            "delivery_channelrequest": ALL,
            "delivery_channelstate": ALL,
            "delivery_delivery": ALL,
            "reports_reportmail": "is_taken, done_at, error, excel, pdf",
            "security_feed": ALL,
        },
    ),
    "eve_tro_ly": Role(
        "DB_TRO_LY_PASSWORD",
        adds=(
            "assistant_aisettings",
            "assistant_ask",
            "audit_auditevent",
            BRAIN,
            "brain_page",
            "brain_pageversion",
            "chat_hint",
            "chat_step",
            "delivery_delivery",
            "expiry_expiry",
            "runs_run",
            "runs_target",
            "work_task",
        ),
        changes={
            "assistant_aicard": ALL,
            "assistant_aikey": ALL,
            "assistant_aisettings": ALL,
            "assistant_ask": ALL,
            BRAIN: ALL,
            "brain_page": ALL,
            "chat_chat": ALL,
            "chat_hint": ALL,
            "chat_step": ALL,
            "chat_turn": ALL,
            "work_task": ALL,
        },
        drops=(BRAIN,),
        more=(
            "chat_attachment",
            "chat_chat",
            "chat_folder",
            "chat_hint",
            "chat_seen",
            "chat_step",
            "chat_turn",
        ),
    ),
}
# Tài khoản: biến trong .env chứa mật khẩu của nó.
VARIABLES = {run_roles.RUNNER: "DB_RUN_PASSWORD"} | {
    name: role.variable for name, role in ROLES.items()
}
# Chỉ các tài khoản này có lúc làm việc thay một người, nên phải chịu luật giấu dữ liệu của chi
# nhánh khác. Các tài khoản còn lại luôn làm việc cho cả hệ thống.
LIMITED = {"eve_app", "eve_cong", "eve_tro_ly"}


def row_rule(name):
    return "NOBYPASSRLS" if name in LIMITED else "BYPASSRLS"


def path_of(name):
    """search_path của tài khoản."""
    if name == run_roles.RUNNER:
        return f"{VEIL_RUN}, {VEIL}, public"
    return f"{VEIL}, public" if name in ROLES and ROLES[name].is_veiled else "public"


def unveil():
    """Gỡ view trước khi đổi cấu trúc bảng, PostgreSQL không cho đổi cột mà view đang dùng."""
    return f"DROP SCHEMA IF EXISTS {VEIL}, {VEIL_RUN} CASCADE"


def _views(columns):
    """columns: các cột của accounts_user. Cột thêm về sau tự có trong view, chạy lại là đủ."""
    shown = ", ".join(f"''::varchar AS {name}" if name == "password" else name for name in columns)
    yield unveil()
    yield f"CREATE SCHEMA {VEIL}"
    yield f"CREATE SCHEMA {VEIL_RUN}"
    yield f"CREATE VIEW {VEIL}.{USERS} AS SELECT {shown} FROM public.{USERS}"  # noqa: S608
    # Bộ chạy lệnh chỉ cần biết phiên đăng nhập còn hay hết, xem runs/grants.py.
    mark = "encode(sha256(convert_to(session_key, 'UTF8')), 'hex')"
    yield (
        f"CREATE VIEW {VEIL_RUN}.{SESSIONS} AS SELECT {mark}::varchar AS session_key, "  # noqa: S608
        f"''::text AS session_data, expire_date FROM public.{SESSIONS}"
    )
    # Lệnh backup của bản cũ chép cả hai schema này, không có quyền thì cả lượt backup lỗi.
    yield f"GRANT USAGE ON SCHEMA {VEIL}, {VEIL_RUN} TO eve_backup"
    yield f"GRANT SELECT ON ALL TABLES IN SCHEMA {VEIL}, {VEIL_RUN} TO eve_backup"


def _role(name, role, tables):
    yield f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {name}"
    yield f"GRANT USAGE ON SCHEMA public TO {name}"
    if role.is_veiled:
        yield f"GRANT USAGE ON SCHEMA {VEIL} TO {name}"
        yield f"GRANT SELECT ON {VEIL}.{USERS} TO {name}"
    reads = role.reads
    if reads is WIDE:
        reads = [table for table in tables if not table.startswith(PRIVATE)]
    shown = {*reads, *role.more}
    yield f"GRANT SELECT ON {', '.join(f'public.{table}' for table in sorted(shown))} TO {name}"
    for table, columns in role.peeks.items():
        yield f"GRANT SELECT ({columns}) ON public.{table} TO {name}"
    for table in role.adds:
        # Django đọc lại khoá chính của dòng vừa thêm.
        what = "INSERT" if table in shown else "INSERT, SELECT (id)"
        yield f"GRANT {what} ON public.{table} TO {name}"
    for table, columns in role.changes.items():
        what = "UPDATE" if columns == ALL else f"UPDATE ({columns})"
        yield f"GRANT {what} ON public.{table} TO {name}"
    for table in role.drops:
        # Xoá phiên đã hết hạn chỉ cần đọc cột hạn, không cần thấy mã phiên của ai.
        if table == SESSIONS:
            yield f"GRANT SELECT (expire_date) ON public.{table} TO {name}"
        yield f"GRANT DELETE ON public.{table} TO {name}"


def statements(tables, columns):
    """Mọi câu lệnh đặt quyền, chạy bằng tài khoản sở hữu bảng. tables: mọi bảng đang có."""
    yield from _views(columns)
    yield from run_roles.grants()
    yield f"GRANT USAGE ON SCHEMA {VEIL}, {VEIL_RUN} TO {run_roles.RUNNER}"
    yield f"GRANT SELECT ON {VEIL}.{USERS}, {VEIL_RUN}.{SESSIONS} TO {run_roles.RUNNER}"
    for name, role in ROLES.items():
        yield from _role(name, role, tables)


def apply(connection):
    """Đặt lại quyền của mọi tài khoản trong một cơ sở dữ liệu. Tài khoản phải có sẵn."""
    with connection.cursor() as cursor:
        found = connection.introspection.get_table_list(cursor)
        tables = sorted(table.name for table in found if table.type == "t")
        cursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
            [USERS],
        )
        columns = [name for (name,) in cursor.fetchall()]
        for statement in statements(tables, columns):
            cursor.execute(statement)
        scope.apply(cursor)
