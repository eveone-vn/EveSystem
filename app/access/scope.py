"""Giấu dữ liệu của chi nhánh khác, chặn ngay trong PostgreSQL (row level security).

Mỗi yêu cầu của người không có quyền ở mọi chi nhánh thì báo cho PostgreSQL biết được thấy những
chi nhánh nào, chức năng nào. Từ đó mọi câu truy vấn, kể cả đếm, tìm kiếm, nối bảng, chỉ thấy đúng
dòng của các chi nhánh ấy, nên trang viết sau này không thể quên lọc. Không báo gì thì thấy hết:
Super Admin, các container nền.

Bảng nào có liên quan tới thiết bị, chi nhánh thì phải khai ở TABLES hoặc OPEN, có bài thử soát lại.
"""

from contextlib import contextmanager
from contextvars import ContextVar

from django.db import DatabaseError, connection
from django.db.backends.signals import connection_created
from django.dispatch import receiver

NAME = "eve_chi_nhanh"
SITES, PARTS, USER = "eve.chi_nhanh", "eve.chuc_nang", "eve.nguoi"


def _setting(name, kind):
    """Trong ngoặc SELECT để PostgreSQL chỉ đọc một lần cho cả câu truy vấn, không phải mỗi dòng."""
    return f"(SELECT nullif(current_setting('{name}', true), '')::{kind})"  # noqa: S608


FREE = f"{_setting(SITES, 'text')} IS NULL"
ME = _setting(USER, "bigint")


def _here(column):
    """Chi nhánh này nằm trong phạm vi của trang đang mở. NULL là thứ chưa gán, tính là số 0."""
    return f"coalesce({column}, 0) = ANY ({_setting(SITES, 'bigint[]')}::bigint[])"


def _allowed(part, column):
    """Thêm điều kiện: người này được xem chức năng đó ở chi nhánh đó."""
    code = part if part.startswith("CASE") else f"'{part}'"
    mark = f"({code} || ':' || coalesce({column}, 0))"
    return f"({_here(column)} AND {mark} = ANY ({_setting(PARTS, 'text[]')}::text[]))"


def _via(parent, column):
    """Thấy được dòng cha thì thấy dòng con. Dòng cha đã tự lọc theo quy tắc của nó."""
    return f"EXISTS (SELECT 1 FROM {parent} cha WHERE cha.id = {column})"  # noqa: S608


def _device(part=None, column="device_id"):
    if part is None:
        return _via("inventory_device", column)
    rule = _allowed(part, "cha.site_id")
    return f"EXISTS (SELECT 1 FROM inventory_device cha WHERE cha.id = {column} AND {rule})"  # noqa: S608


def _place(part):
    """Có thiết bị thì theo thiết bị, không thì theo chi nhánh."""
    here = _allowed(part, "site_id")
    return f"(CASE WHEN device_id IS NULL THEN {here} ELSE {_device(part)} END)"


NO_PLACE = "device_id IS NULL AND site_id IS NULL"


def _mine(part, *columns):
    """Không gắn với đâu thì người có tên trong đó vẫn thấy."""
    return f"({NO_PLACE} AND {ME} IN ({', '.join(columns)})) OR {_place(part)}"


def _links(part, table, key, own):
    """Nối tới nhiều thiết bị: thấy ít nhất một thiết bị là thấy. own: khi không nối tới đâu."""
    return f"eve_noi('{part}', '{table}', '{key}', id, {own})"


# Second Brain gom chữ của mọi chức năng, nên từng dòng theo chức năng gốc của nó.
KINDS = {
    "site": "tb",
    "device": "tb",
    "task": "cv",
    "plan": "kh",
    "procedure": "qt",
    "expiry": "hh",
    "incident": "sc",
    "backup": "bm",
    "playbook": "cl",
    "finding": "at",
    "diagram": "sd",
    "subnet": "ip",
    "config": "bt",
    "page": "sb",
    "document": "sb",
}
KIND = f"CASE kind {' '.join(f"WHEN '{kind}' THEN '{part}'" for kind, part in KINDS.items())} END"
# Không gắn với đâu thì mọi người dùng chức năng đó đều thấy.
ANY_PLACE = "split_part(quyen, ':', 1)"


def _anywhere(part):
    """Có chức năng này ở ít nhất một chi nhánh."""
    code = part if part.startswith("CASE") else f"'{part}'"
    held = f"SELECT {ANY_PLACE} FROM unnest({_setting(PARTS, 'text[]')}::text[]) quyen"  # noqa: S608
    return f"{code} IN ({held})"


def _loose(part):
    return f"({NO_PLACE} AND {_anywhere(part)}) OR {_place(part)}"


TABLES = {
    # Tên chi nhánh, thiết bị hiện ở mọi chức năng nên không đòi quyền ở mục Thiết bị.
    "inventory_site": _here("id"),
    "inventory_device": _here("site_id"),
    "inventory_rack": _here("site_id"),
    "inventory_modulemove": _device("tb", "module_id"),
    "ipam_vlan": _allowed("ip", "site_id"),
    "ipam_subnet": _allowed("ip", "site_id"),
    "ipam_ipaddress": _via("ipam_subnet", "subnet_id"),
    "ipam_arpseen": _allowed("ip", "site_id"),
    "diagram_link": f"{_device('sd', 'a_id')} AND {_device('sd', 'b_id')}",
    "diagram_internetline": _device(),
    "diagram_neighbour": _device("sd"),
    "diagram_lldpread": _device("sd"),
    "diagram_serverrole": _device("sd"),
    "diagram_backupcopy": _device("sd", "nas_id"),
    "diagram_zone": _allowed("sd", "site_id"),
    "diagram_zone_vlans": _via("diagram_zone", "zone_id"),
    "diagram_zonerule": _via("diagram_zone", "source_id"),
    "diagram_openpolicy": _via("diagram_zone", "source_id"),
    "stock_slip": f"device_id IS NULL OR {_device()}",
    # Biên bản chỉ có vật tư thì không thuộc chi nhánh nào.
    "stock_handover": _links("vt", "stock_handoverline", "handover_id", "true"),
    "stock_handoverphoto": _via("stock_handover", "handover_id"),
    "stock_handoverline": f"device_id IS NULL OR {_device()}",
    "work_task": _mine("cv", "assignee_id", "giver_id"),
    "work_taskstep": _via("work_task", "task_id"),
    "work_tasknote": _via("work_task", "task_id"),
    "work_photo": _via("work_task", "task_id"),
    "plans_plan": _mine("kh", "owner_id", "assignee_id"),
    "expiry_expiry": _place("hh"),
    "reports_reportnote": _allowed("bc", "site_id"),
    "reports_reportmail": _allowed("bc", "site_id"),
    "reports_incidentbrief": _via("alerts_incident", "incident_id"),
    "monitor_monitor": _device(),
    "monitor_agentcertificate": _device("tb"),
    "monitor_dhcppool": _device(),
    "brain_page": _loose("sb"),
    "brain_pageversion": _via("brain_page", "page_id"),
    "brain_entry": _loose(KIND),
    "alerts_incident": _place("sc"),
    "alerts_incidentevent": _via("alerts_incident", "incident_id"),
    "alerts_message_incidents": _via("alerts_incident", "incident_id"),
    "alerts_message": _allowed("sc", "site_id"),
    "alerts_maintenance": f"(CASE WHEN device_id IS NULL THEN {_here('site_id')} "
    f"ELSE {_device()} END)",
    "alerts_normalflow": _device("sc"),
    "alerts_devicethreshold": _device(),
    "delivery_delivery": f"message_id IS NOT NULL AND {_via('alerts_message', 'message_id')}",
    "backups_backupsource": _device("bm"),
    "backups_backupjob": _via("backups_backupsource", "source_id"),
    "backups_backupresult": _via("backups_backupsource", "source_id"),
    "directory_controller": _device("at"),
    "directory_check": _device("at"),
    "runs_grant": f"user_id = {ME}",
    "runs_grant_devices": _device("cl"),
    "runs_schedule": _links("cl", "runs_schedule_devices", "schedule_id", "true"),
    "runs_schedule_devices": _device("cl"),
    "runs_run": f"user_id = {ME} OR " + _links("cl", "runs_target", "run_id", "false"),
    "runs_target": _device("cl"),
    "runs_event": _via("runs_target", "target_id"),
    "security_finding": f"device_id IS NOT NULL AND {_device('at')}",
    "security_findingevent": _via("security_finding", "finding_id"),
    "security_scanrange": _allowed("at", "site_id"),
    "scans_scan": f"range_id IS NOT NULL AND {_via('security_scanrange', 'range_id')}",
    "scans_scanhost": _via("scans_scan", "scan_id"),
    "connect_deviceaccount": _device(),
    "connect_hostkey": _device(),
    "connect_session": _device("kn"),
    "changes_change": f"{ME} IN (requester_id, approver_id, performer_id) OR "
    + _links("td", "changes_change_devices", "change_id", "false"),
    "changes_change_devices": _device("td"),
    "configs_configcopy": _device("bt"),
    "configs_configtext": _device("bt"),
    "configs_configrun": _device("bt"),
    "configs_restorefile": _via("configs_configcopy", "copy_id"),
    "rollback_rollback": _device("bt"),
    "rollback_line": _via("rollback_rollback", "rollback_id"),
    "journal_entry": _device("nt"),
    "journal_seen": _device("nt"),
    "journal_ear": _device("nt"),
    "journal_alarm": _device("nt"),
    "hardening_check": _device("at"),
    # Ai đang trực thì cả nhóm cần biết. Lời dặn, việc trong ca của người khác thì trang tự ẩn.
    "shifts_handover": _anywhere("gc"),
    "wall_screen": f"site_id IS NULL OR {_here('site_id')}",
    # Câu hỏi AI chép nguyên nội dung của trang gốc, nên chỉ người hỏi thấy.
    "assistant_ask": f"user_id = {ME}",
    "assess_need": _allowed("sd", "site_id"),
    "assess_statement": _allowed("sd", "site_id"),
    "assess_score": _allowed("sd", "site_id"),
    "assess_choice": _allowed("sd", "site_id"),
    "assess_made": _allowed("sd", "site_id"),
}
# Có trỏ tới chi nhánh, thiết bị nhưng ai cũng đọc được, vì chỉ dùng để tính quyền.
OPEN = {"access_member_sites", "access_own", "access_ask"}

# Bảng nối tới nhiều thiết bị. Chạy bằng quyền chủ bảng để biết dòng không nối tới đâu khác với dòng
# chỉ nối tới thiết bị của chi nhánh khác.
LINKED = f"""
    CREATE FUNCTION eve_noi(phan text, bang text, cot text, ma anyelement, trong boolean)
      RETURNS boolean LANGUAGE plpgsql STABLE SECURITY DEFINER
      SET search_path = pg_catalog, public AS $$
    DECLARE dem bigint; thay boolean;
    BEGIN
      IF coalesce(current_setting('{SITES}', true), '') = '' THEN RETURN true; END IF;
      EXECUTE format('SELECT count(*), '
        'bool_or(d.site_id = ANY ($2) AND $3 || d.site_id = ANY ($4)) '
        'FROM public.%I n JOIN public.inventory_device d ON d.id = n.device_id WHERE n.%I = $1',
        bang, cot) INTO dem, thay USING ma, current_setting('{SITES}')::bigint[], phan || ':',
        current_setting('{PARTS}')::text[];
      RETURN CASE WHEN dem = 0 THEN trong OR 0 = ANY (current_setting('{SITES}')::bigint[])
        ELSE coalesce(thay, false) END;
    END $$
"""  # noqa: S608


def close(cursor):
    """Gỡ hết, trước khi đổi cấu trúc bảng hoặc trước khi quay về bản cũ."""
    cursor.execute("SELECT schemaname, tablename FROM pg_policies WHERE policyname = %s", [NAME])
    for schema, table in cursor.fetchall():
        cursor.execute(f'DROP POLICY {NAME} ON "{schema}"."{table}"')
        cursor.execute(f'ALTER TABLE "{schema}"."{table}" DISABLE ROW LEVEL SECURITY')
    cursor.execute("DROP FUNCTION IF EXISTS eve_noi")


def apply(cursor):
    """Chạy bằng tài khoản sở hữu bảng. Chủ bảng không bị giới hạn."""
    close(cursor)
    cursor.execute(LINKED)
    for table, rule in TABLES.items():
        cursor.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # Vế đầu trả lời ngay khi không giới hạn, khỏi phải tra bảng cha.
        cursor.execute(f"CREATE POLICY {NAME} ON {table} USING ({FREE} OR {rule})")


# Phạm vi đang áp dụng ở luồng này, để kết nối vừa mở lại cũng có.
NOTHING = ("", "", "")
_now = ContextVar("pham_vi", default=NOTHING)
_known = ContextVar("da_hoi", default=None)


def _tell(*values):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config(%s, %s, false), set_config(%s, %s, false), "
            "set_config(%s, %s, false)",
            [word for pair in zip((SITES, PARTS, USER), values, strict=True) for word in pair],
        )


@contextmanager
def _within(wanted):
    before, kept = _now.get(), _known.get()
    if before == wanted:
        yield
        return
    _tell(*wanted)
    _now.set(wanted)
    _known.set({})
    try:
        yield
    finally:
        _now.set(before)
        _known.set(kept)
        try:
            _tell(*before)
        except DatabaseError:
            # Giao dịch đã hỏng: lúc nó quay lại thì phạm vi cũng quay lại. Ngoài giao dịch thì bỏ
            # hẳn kết nối này, kết nối mới tự nhận phạm vi đang áp dụng.
            if not connection.in_atomic_block:
                connection.close()


def only(sites, rights):
    """Bên trong chỉ thấy dữ liệu của các chi nhánh này, đúng các chức năng người đó được xem.

    sites=None là mọi nơi người đó có quyền. Super Admin thì không giới hạn.
    """
    if rights.is_super:
        return everything()
    sites = rights.all_places if sites is None else sites
    # -2 không phải chi nhánh nào, có sẵn để danh sách rỗng vẫn là có giới hạn.
    places = ",".join(map(str, sorted({-2, *sites})))
    return _within((f"{{{places}}}", f"{{{','.join(rights.marks)}}}", str(rights.user.pk)))


def everything():
    """Việc EveSystem tự làm trong lúc trả lời một người: xếp tin cảnh báo, ghi chỉ mục."""
    return _within(NOTHING)


def is_limited():
    return bool(_now.get()[0])


def visible(name, read):
    """Mã thiết bị, địa chỉ IP được thấy, để lọc số liệu nằm ngoài PostgreSQL (Prometheus, kho nhật
    ký). None là không giới hạn. Mỗi trang chỉ đọc một lần.
    """
    if not is_limited():
        return None
    known = _known.get()
    if name not in known:
        known[name] = set(read())
    return known[name]


@receiver(connection_created)
def _again(connection, **_):
    if is_limited():
        _tell(*_now.get())
