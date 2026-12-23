from django.db import migrations

# Lớp 1: trigger chặn sửa, xoá với mọi tài khoản.
# Lớp 2: tài khoản eve_app của ứng dụng không có quyền sửa, xoá bảng này.
FORWARD = """
CREATE FUNCTION audit_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Nhật ký kiểm toán chỉ được thêm' USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_auditevent
  FOR EACH STATEMENT EXECUTE FUNCTION audit_block_change();

DO $$ BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'eve_app') THEN
    REVOKE UPDATE, DELETE, TRUNCATE ON audit_auditevent FROM eve_app;
  END IF;
END $$;
"""

BACKWARD = """
DROP TRIGGER audit_append_only ON audit_auditevent;
DROP FUNCTION audit_block_change();
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
