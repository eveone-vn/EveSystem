from django.db import migrations

# Bản đã lưu không sửa, không xoá được. Chỉ ghi được người duyệt, giờ duyệt, một lần.
FORWARD = """
CREATE FUNCTION playbooks_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.approved_at IS NULL
     AND NEW.approved_at IS NOT NULL AND NEW.approved_by_id IS NOT NULL
     AND to_jsonb(NEW) - 'approved_at' - 'approved_by_id'
       = to_jsonb(OLD) - 'approved_at' - 'approved_by_id'
  THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'Bản đã lưu của kịch bản, không sửa, không xoá được'
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER playbooks_version_locked BEFORE UPDATE OR DELETE ON playbooks_playbookversion
  FOR EACH ROW EXECUTE FUNCTION playbooks_block_change();
"""

BACKWARD = """
DROP TRIGGER playbooks_version_locked ON playbooks_playbookversion;
DROP FUNCTION playbooks_block_change();
"""


class Migration(migrations.Migration):
    dependencies = [("playbooks", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
