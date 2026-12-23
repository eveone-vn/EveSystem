from django.db import migrations

# Lớp bảo vệ thứ hai sau ứng dụng: việc đã chốt không sửa, không xoá được.
# Ghi bổ sung chỉ thêm được, chỉ thêm cho việc đã chốt là quy tắc của ứng dụng.
FORWARD = """
CREATE FUNCTION work_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Nội dung đã chốt, không sửa hoặc xoá được' USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER work_task_locked BEFORE UPDATE OR DELETE ON work_task
  FOR EACH ROW WHEN (OLD.closed_at IS NOT NULL) EXECUTE FUNCTION work_block_change();

CREATE TRIGGER work_note_locked BEFORE UPDATE OR DELETE ON work_tasknote
  FOR EACH ROW EXECUTE FUNCTION work_block_change();
"""

BACKWARD = """
DROP TRIGGER work_note_locked ON work_tasknote;
DROP TRIGGER work_task_locked ON work_task;
DROP FUNCTION work_block_change();
"""


class Migration(migrations.Migration):
    dependencies = [("work", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
