"""Только чтение. Усечённые образцы из учебной базы для защиты."""
import os
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine

root = Path(os.environ["LOCALAPPDATA"]) / "MassageStudioBT51"
engine = create_engine(dotenv_values(root / ".env")["DATABASE_URL"])
with engine.connect() as connection:
    connection.exec_driver_sql("SET TRANSACTION READ ONLY")
    print(connection.exec_driver_sql("SELECT version()").scalar().split(",")[0])
    sql = Path(__file__).with_name("check_data.sql").read_text(encoding="utf-8-sig")
    for query in sql.split(";"):
        if query.strip():
            result = connection.exec_driver_sql(query)
            for item in result.mappings():
                print(dict(item))
    for query in [
        "SELECT username, left(password_hash,45) || '...' AS hash_prefix FROM users WHERE username IN ('client','staff')",
        "SELECT client_id,left(convert_from(ciphertext,'UTF8'),42) || '...' AS encrypted_prefix FROM contraindications LIMIT 2",
        "SELECT status, count(*) FROM appointments GROUP BY status ORDER BY status",
        "SELECT action,outcome,count(*) FROM audit_events WHERE outcome <> 'ok' GROUP BY action,outcome"
    ]:
        for item in connection.exec_driver_sql(query).mappings():
            print(dict(item))
