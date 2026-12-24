from django.db import migrations

# Lớp bảo vệ thứ hai sau ứng dụng: không xuất quá tồn, phiếu chỉ thêm, biên bản đã ký thì khoá.
FORWARD = """
CREATE FUNCTION stock_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Phiếu, biên bản đã khoá, không sửa hoặc xoá được'
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE FUNCTION stock_check_left() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  stock_left bigint;
BEGIN
  PERFORM 1 FROM stock_item WHERE id = NEW.item_id FOR UPDATE;
  SELECT COALESCE(SUM(CASE WHEN kind = 'in' THEN quantity ELSE -quantity END), 0)
    INTO stock_left FROM stock_slip WHERE item_id = NEW.item_id;
  IF stock_left < NEW.quantity THEN
    RAISE EXCEPTION 'Xuất % nhưng chỉ còn %', NEW.quantity, stock_left
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION stock_block_locked_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  parent bigint;
BEGIN
  parent := CASE WHEN TG_OP = 'INSERT' THEN NEW.handover_id ELSE OLD.handover_id END;
  PERFORM 1 FROM stock_handover
    WHERE id = parent AND (signed_at IS NOT NULL OR cancel_reason <> '');
  IF FOUND THEN
    RAISE EXCEPTION 'Biên bản đã khoá, không đổi nội dung được'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE TRIGGER stock_slip_append_only BEFORE UPDATE OR DELETE ON stock_slip
  FOR EACH ROW EXECUTE FUNCTION stock_block_change();
CREATE TRIGGER stock_slip_left BEFORE INSERT ON stock_slip
  FOR EACH ROW WHEN (NEW.kind = 'out') EXECUTE FUNCTION stock_check_left();
CREATE TRIGGER stock_handover_locked BEFORE UPDATE OR DELETE ON stock_handover
  FOR EACH ROW WHEN (OLD.signed_at IS NOT NULL OR OLD.cancel_reason <> '')
  EXECUTE FUNCTION stock_block_change();
CREATE TRIGGER stock_line_locked BEFORE INSERT OR UPDATE OR DELETE ON stock_handoverline
  FOR EACH ROW EXECUTE FUNCTION stock_block_locked_line();
CREATE TRIGGER stock_photo_locked BEFORE UPDATE OR DELETE ON stock_handoverphoto
  FOR EACH ROW EXECUTE FUNCTION stock_block_locked_line();
"""

BACKWARD = """
DROP TRIGGER stock_photo_locked ON stock_handoverphoto;
DROP TRIGGER stock_line_locked ON stock_handoverline;
DROP TRIGGER stock_handover_locked ON stock_handover;
DROP TRIGGER stock_slip_left ON stock_slip;
DROP TRIGGER stock_slip_append_only ON stock_slip;
DROP FUNCTION stock_block_locked_line();
DROP FUNCTION stock_check_left();
DROP FUNCTION stock_block_change();
"""


class Migration(migrations.Migration):
    dependencies = [("stock", "0001_kho_ban_giao")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
