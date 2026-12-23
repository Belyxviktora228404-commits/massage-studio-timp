-- psql -d <пустая_база> -f database/init.sql
-- Альтернативный способ создания структуры вместо python -m database.init_db
\set ON_ERROR_STOP on
BEGIN;
\ir schema.sql
INSERT INTO roles(name) VALUES ('client'), ('employee'), ('admin');
COMMIT;