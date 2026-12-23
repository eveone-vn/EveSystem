from django.db import migrations

# Backup chỉ cần đọc bảng của EveSystem. Quyền pg_read_all_data trước đây cho đọc cả mật khẩu băm
# của các tài khoản cơ sở dữ liệu. Máy cài từ bản cũ phải tự thu hồi, xem docs/cai-dat-van-hanh.md.
FORWARD = """
DO $$ BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'eve_backup') THEN
    GRANT USAGE ON SCHEMA public TO eve_backup;
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO eve_backup;
    GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO eve_backup;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO eve_backup;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON SEQUENCES TO eve_backup;
  END IF;
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, migrations.RunSQL.noop)]
