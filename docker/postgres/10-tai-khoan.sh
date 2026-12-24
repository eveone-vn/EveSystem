#!/bin/bash
# Chỉ chạy một lần, khi cơ sở dữ liệu còn trống.
# eve_owner: tạo, sửa cấu trúc bảng. eve_app: đọc, ghi dữ liệu. eve_backup: chỉ đọc
# bảng của EveSystem, quyền này do lệnh migrate cấp vì lúc này chưa có bảng.
# eve_run: bộ chạy lệnh, quyền do lệnh tai_khoan_db của container khoi-tao cấp.
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v db="$POSTGRES_DB" -v owner_pw="$DB_OWNER_PASSWORD" -v app_pw="$DB_APP_PASSWORD" -v backup_pw="$DB_BACKUP_PASSWORD" \
  -v run_pw="$DB_RUN_PASSWORD" <<'SQL'
CREATE ROLE eve_owner LOGIN PASSWORD :'owner_pw';
CREATE ROLE eve_app LOGIN PASSWORD :'app_pw';
CREATE ROLE eve_backup LOGIN PASSWORD :'backup_pw';
CREATE ROLE eve_run LOGIN PASSWORD :'run_pw';

ALTER DATABASE :"db" OWNER TO eve_owner;
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO eve_app, eve_backup, eve_run;

ALTER SCHEMA public OWNER TO eve_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO eve_app;

ALTER DEFAULT PRIVILEGES FOR ROLE eve_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO eve_app;
ALTER DEFAULT PRIVILEGES FOR ROLE eve_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO eve_app;
SQL
