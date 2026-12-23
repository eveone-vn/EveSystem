from django.db import migrations

# Bản cũ của trang không sửa được. Vẫn xoá được, vì trang xoá quá 30 ngày thì mất hẳn.
FORWARD = """
CREATE FUNCTION brain_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Bản đã lưu của trang, không sửa được' USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER brain_version_locked BEFORE UPDATE ON brain_pageversion
  FOR EACH ROW EXECUTE FUNCTION brain_block_change();
"""

BACKWARD = """
DROP TRIGGER brain_version_locked ON brain_pageversion;
DROP FUNCTION brain_block_change();
"""


class Migration(migrations.Migration):
    dependencies = [("brain", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
