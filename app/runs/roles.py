"""Quyền cơ sở dữ liệu của phần chạy lệnh. khoi-tao đặt lại mỗi lần cập nhật.

eve_run: tài khoản riêng của container chay-lenh. Đọc được kịch bản, lần chạy, chỉ ghi được kết quả.
eve_app: mọi container còn lại. Tạo được yêu cầu chạy, không ghi được kết quả thay bộ chạy lệnh.
"""

RUNNER = "eve_run"
READS = [
    "accounts_user",
    "changes_change",
    "changes_change_devices",
    "configs_configcopy",
    "configs_configrun",
    "connect_deviceaccount",
    "connect_hostkey",
    "diagram_link",
    "diagram_neighbour",
    "django_session",
    "inventory_device",
    "inventory_site",
    "playbooks_playbook",
    "playbooks_playbookversion",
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
ADDS = ["audit_auditevent", "configs_configrun", "runs_event", "runs_run", "runs_target"]
CHANGES = {
    "connect_deviceaccount": "is_lost",
    "connect_hostkey": "refused, refused_at",
    "runs_grant": "token, ended_at, end_reason",
    "runs_run": "state, started_at, ended_at, note",
    "runs_schedule": "next_at",
    "runs_target": "state, started_at, ended_at, note, before_id, after_id",
}
# Bảng: những cột eve_app được sửa. Trống là chỉ thêm, ngoài ra không bảng nào xoá được.
APP_CHANGES = {
    "runs_proof": "",
    "runs_grant": "signature, token, ended_at, end_reason",
    "runs_grant_devices": "",
    "runs_run": "signature, stop_asked, schedule_id",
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
        yield f"GRANT INSERT, SELECT (id) ON {table} TO {RUNNER}"
        if table != "runs_run":  # khoá chính là UUID, không có bộ đếm
            yield f"GRANT USAGE ON SEQUENCE {table}_id_seq TO {RUNNER}"
    for table, columns in CHANGES.items():
        yield f"GRANT UPDATE ({columns}) ON {table} TO {RUNNER}"
    yield "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON runs_event FROM eve_app"
    for table, columns in APP_CHANGES.items():
        yield f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM eve_app"
        if columns:
            yield f"GRANT UPDATE ({columns}) ON {table} TO eve_app"
