#!/bin/bash
# Chỉ chạy một lần, khi cơ sở dữ liệu còn trống.
# eve_owner: tạo, sửa cấu trúc bảng. eve_app: đọc, ghi dữ liệu. eve_backup: chỉ đọc
# bảng của EveSystem, quyền này do lệnh migrate cấp vì lúc này chưa có bảng.
# Các container còn lại mỗi nơi một tài khoản. Ở đây chỉ đặt chỗ, vì bản backup có câu lệnh cấp quyền cho chúng.
# Mật khẩu, quyền do lệnh tai_khoan_db của container khoi-tao đặt.
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v db="$POSTGRES_DB" -v owner_pw="$DB_OWNER_PASSWORD" -v app_pw="$DB_APP_PASSWORD" -v backup_pw="$DB_BACKUP_PASSWORD" <<'SQL'
CREATE ROLE eve_owner LOGIN PASSWORD :'owner_pw';
CREATE ROLE eve_app LOGIN PASSWORD :'app_pw';
CREATE ROLE eve_backup LOGIN BYPASSRLS PASSWORD :'backup_pw';
CREATE ROLE eve_run;
CREATE ROLE eve_cong;
CREATE ROLE eve_doc;
CREATE ROLE eve_theo_doi;
CREATE ROLE eve_chep;
CREATE ROLE eve_nen;
CREATE ROLE eve_canh_bao;
CREATE ROLE eve_gui_tin;
CREATE ROLE eve_tro_ly;

ALTER DATABASE :"db" OWNER TO eve_owner;
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO eve_app, eve_backup;

ALTER SCHEMA public OWNER TO eve_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO eve_app;

ALTER DEFAULT PRIVILEGES FOR ROLE eve_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO eve_app;
ALTER DEFAULT PRIVILEGES FOR ROLE eve_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO eve_app;
SQL
