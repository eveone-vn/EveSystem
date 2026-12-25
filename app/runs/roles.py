"""Quyền cơ sở dữ liệu của phần chạy lệnh. khoi-tao đặt lại mỗi lần cập nhật.

eve_run: container chay-lenh. Đọc được kịch bản, lần chạy, chỉ ghi được kết quả. Tài khoản người
dùng, phiên đăng nhập chỉ thấy qua view đã che, xem core/dbroles.py.
eve_app: container web. Tạo được yêu cầu chạy, không ghi được kết quả thay bộ chạy lệnh.
"""

RUNNER = "eve_run"
READS = [
    # Tính quyền của người đã yêu cầu chạy.
    "access_member",
    "access_member_sites",
    "access_own",
    "access_role",
    "changes_change",
    "changes_change_devices",
    "configs_configcopy",
    "configs_configrun",
    "configs_restorefile",
    "connect_deviceaccount",
    "connect_hostkey",
    "diagram_link",
    "diagram_neighbour",
    "directory_check",
    "directory_controller",
    "inventory_device",
    "inventory_site",
    "journal_entry",
    "playbooks_playbook",
    "playbooks_playbookversion",
    "rollback_line",
    "rollback_rollback",
    "runs_brake",
    "runs_event",
    "runs_grant",
    "runs_grant_devices",
    "runs_proof",
    "runs_run",
    "runs_schedule",
    "runs_schedule_devices",
    "runs_target",
]
# Lịch tới giờ thì bộ chạy lệnh tự lập lần chạy.
ADDS = [
    "audit_auditevent",
    "configs_configrun",
    "directory_controller",
    "rollback_line",
    "runs_event",
    "runs_run",
    "runs_target",
]
# Khoá chính không phải số tự tăng.
WITHOUT_COUNTER = {"directory_controller", "runs_run"}
CHANGES = {
    "connect_deviceaccount": "is_lost",
    "connect_hostkey": "refused, refused_at",
    "directory_check": "state, ended_at, note, result, counts, token",
    "directory_controller": "port, mark, read_point, read_user, unlock_point, unlock_user, "
    "computer, proven_at",
    "rollback_rollback": "state, note, started_at, ended_at, before_id, after_id",
    "runs_grant": "token, ended_at, end_reason",
    "runs_run": "token, state, started_at, ended_at, note",
    "runs_schedule": "next_at",
    "runs_target": "state, started_at, ended_at, note, before_id, after_id",
}
# Bảng: những cột eve_app được sửa. Trống là chỉ thêm, ngoài ra không bảng nào xoá được.
APP_CHANGES = {
    "rollback_rollback": "stop_asked",
    "runs_proof": "",
    "runs_grant": "signature, token, ended_at, end_reason",
    "runs_grant_devices": "",
    "runs_run": "signature, token, stop_asked, schedule_id",
    "runs_target": "",
}


def grants():
    """Từng câu lệnh, chạy bằng tài khoản sở hữu bảng."""
    yield f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {RUNNER}"
    yield f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {RUNNER}"
    yield f"GRANT USAGE ON SCHEMA public TO {RUNNER}"
    yield f"GRANT SELECT ON {', '.join(READS)} TO {RUNNER}"
    for table in ADDS:
        # Django đọc lại khoá chính của dòng vừa thêm, chỉ cần đọc được cột đó.
        key = "device_id" if table == "directory_controller" else "id"
        yield f"GRANT INSERT, SELECT ({key}) ON {table} TO {RUNNER}"
        if table not in WITHOUT_COUNTER:
            yield f"GRANT USAGE ON SEQUENCE {table}_id_seq TO {RUNNER}"
    for table, columns in CHANGES.items():
        yield f"GRANT UPDATE ({columns}) ON {table} TO {RUNNER}"
    # Cách vào DC chỉ có sau khi thử đạt, nên trang web chỉ gỡ được, không ghi được.
    yield "REVOKE INSERT, UPDATE, TRUNCATE ON directory_controller FROM eve_app"
    yield "REVOKE UPDATE, TRUNCATE ON directory_check FROM eve_app"
    yield "GRANT UPDATE (is_told) ON directory_check TO eve_app"
    yield "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON runs_event FROM eve_app"
    yield "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON rollback_line FROM eve_app"
    for table, columns in APP_CHANGES.items():
        yield f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM eve_app"
        if columns:
            yield f"GRANT UPDATE ({columns}) ON {table} TO eve_app"
