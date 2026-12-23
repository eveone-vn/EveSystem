from django.db import migrations

# Việc đã chốt thì các bước cũng không thêm, sửa, xoá được.
FORWARD = """
CREATE FUNCTION work_block_step_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (
    SELECT FROM work_task
    WHERE id = CASE WHEN TG_OP = 'INSERT' THEN NEW.task_id ELSE OLD.task_id END AND closed_at IS NOT NULL
  ) THEN
    RAISE EXCEPTION 'Việc đã chốt, không sửa được các bước' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE TRIGGER work_step_locked BEFORE INSERT OR UPDATE OR DELETE ON work_taskstep
  FOR EACH ROW EXECUTE FUNCTION work_block_step_change();
"""

BACKWARD = """
DROP TRIGGER work_step_locked ON work_taskstep;
DROP FUNCTION work_block_step_change();
"""


class Migration(migrations.Migration):
    dependencies = [("work", "0003_quy_trinh_ke_hoach")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
