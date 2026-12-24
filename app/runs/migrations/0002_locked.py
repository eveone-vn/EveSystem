from django.db import migrations

# Lịch sử chạy lệnh: chỉ cột tình trạng đổi được, xong rồi thì không đổi được nữa, không dòng nào
# xoá được. runs_frozen(cột...) là danh sách cột được đổi.
FORWARD = """
CREATE FUNCTION runs_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND to_jsonb(NEW) - TG_ARGV = to_jsonb(OLD) - TG_ARGV THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'Lịch sử chạy lệnh không sửa, không xoá được'
    USING ERRCODE = 'insufficient_privilege';
END $$;

-- Ký rồi thì không ký lại.
CREATE FUNCTION runs_sign_once() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.signature <> '' AND NEW.signature <> OLD.signature THEN
    RAISE EXCEPTION 'Đã ký, không ký lại được' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

-- Bản cấu hình cũ bị dọn sau một năm thì ô trỏ tới nó thành trống, ngoài ra không đổi gì.
CREATE FUNCTION runs_only_lose_copy() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (NEW.before_id IS NULL OR NEW.before_id = OLD.before_id)
     AND (NEW.after_id IS NULL OR NEW.after_id = OLD.after_id)
     AND to_jsonb(NEW) - 'before_id' - 'after_id' = to_jsonb(OLD) - 'before_id' - 'after_id'
  THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'Lịch sử chạy lệnh không sửa, không xoá được'
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER runs_event_locked BEFORE UPDATE OR DELETE ON runs_event
  FOR EACH ROW EXECUTE FUNCTION runs_frozen();
CREATE TRIGGER runs_proof_locked BEFORE UPDATE OR DELETE ON runs_proof
  FOR EACH ROW EXECUTE FUNCTION runs_frozen();

CREATE TRIGGER runs_run_locked BEFORE UPDATE OR DELETE ON runs_run
  FOR EACH ROW EXECUTE FUNCTION runs_frozen(
    'signature', 'state', 'stop_asked', 'started_at', 'ended_at', 'note', 'schedule_id');
CREATE TRIGGER runs_run_ended BEFORE UPDATE ON runs_run
  FOR EACH ROW WHEN (OLD.ended_at IS NOT NULL) EXECUTE FUNCTION runs_frozen('stop_asked', 'schedule_id');
CREATE TRIGGER runs_run_signed BEFORE UPDATE ON runs_run
  FOR EACH ROW EXECUTE FUNCTION runs_sign_once();

CREATE TRIGGER runs_target_locked BEFORE UPDATE OR DELETE ON runs_target
  FOR EACH ROW EXECUTE FUNCTION runs_frozen(
    'state', 'note', 'started_at', 'ended_at', 'before_id', 'after_id');
CREATE TRIGGER runs_target_ended BEFORE UPDATE ON runs_target
  FOR EACH ROW WHEN (OLD.ended_at IS NOT NULL) EXECUTE FUNCTION runs_only_lose_copy();

CREATE TRIGGER runs_grant_locked BEFORE UPDATE OR DELETE ON runs_grant
  FOR EACH ROW EXECUTE FUNCTION runs_frozen('signature', 'token', 'ended_at', 'end_reason');
CREATE TRIGGER runs_grant_ended BEFORE UPDATE ON runs_grant
  FOR EACH ROW WHEN (OLD.ended_at IS NOT NULL) EXECUTE FUNCTION runs_frozen('token');
CREATE TRIGGER runs_grant_signed BEFORE UPDATE ON runs_grant
  FOR EACH ROW EXECUTE FUNCTION runs_sign_once();
CREATE TRIGGER runs_grant_devices_locked BEFORE UPDATE OR DELETE ON runs_grant_devices
  FOR EACH ROW EXECUTE FUNCTION runs_frozen();
"""

BACKWARD = """
DROP TRIGGER runs_grant_devices_locked ON runs_grant_devices;
DROP TRIGGER runs_grant_signed ON runs_grant;
DROP TRIGGER runs_grant_ended ON runs_grant;
DROP TRIGGER runs_grant_locked ON runs_grant;
DROP TRIGGER runs_target_ended ON runs_target;
DROP TRIGGER runs_target_locked ON runs_target;
DROP TRIGGER runs_run_signed ON runs_run;
DROP TRIGGER runs_run_ended ON runs_run;
DROP TRIGGER runs_run_locked ON runs_run;
DROP TRIGGER runs_proof_locked ON runs_proof;
DROP TRIGGER runs_event_locked ON runs_event;
DROP FUNCTION runs_only_lose_copy();
DROP FUNCTION runs_sign_once();
DROP FUNCTION runs_frozen();
"""


class Migration(migrations.Migration):
    dependencies = [("runs", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
