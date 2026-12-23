"""Временная схема на отдельном локальном сервере PostgreSQL для pytest и Newman."""
import os
import secrets
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from application import create_app, db
from database.seed import seed


@contextmanager
def sandbox():
    default = Path(os.getenv("LOCALAPPDATA", ".")) / "MassageStudioBT51" / ".env"
    env = dotenv_values(os.getenv("STUDIO_ENV", default), encoding="utf-8-sig",
                        interpolate=False)
    uri = os.getenv("TEST_DATABASE_URL") or env.get("TEST_DATABASE_URL")
    base = os.getenv("DATABASE_URL") or env.get("DATABASE_URL")
    if not uri and base:
        uri = make_url(base).set(database=make_url(base).database + "_test")
    if not uri:
        raise RuntimeError("Укажите отдельную тестовую базу в TEST_DATABASE_URL.")
    url = make_url(uri)
    if (url.get_backend_name() != "postgresql"
            or url.host not in ("localhost", "127.0.0.1", "::1")
            or base and url.database == make_url(base).database
            or url.query or not (url.database or "").endswith("_test")):
        raise RuntimeError("Требуется локальная PostgreSQL с суффиксом _test без параметров URI.")
    name = "checks_" + secrets.token_hex(8)
    engine = create_engine(uri, hide_parameters=True)
    with engine.begin() as conn:
        if conn.scalar(text("select current_database()")) != url.database:
            raise RuntimeError("Непредвиденное имя базы")
        conn.execute(CreateSchema(name))
    try:
        app = create_app({
            "TESTING": True, "SQLALCHEMY_DATABASE_URI": uri,
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "hide_parameters": True,
                "connect_args": {"options": "-csearch_path=" + name},
            },
            "SECRET_KEY": secrets.token_hex(32),
            "FERNET_KEY": Fernet.generate_key().decode(),
            "DEMO_PASSWORD": "A1!" + secrets.token_urlsafe(16),
            "SESSION_COOKIE_SECURE": False,
        })
        with app.app_context():
            try:
                if db.session.scalar(text("select current_schema()")) != name:
                    raise RuntimeError("Подключена неверная схема")
                db.create_all()
                seed()
            finally:
                db.session.remove()
        try:
            yield app
        finally:
            with app.app_context():
                db.engine.dispose()
    finally:
        with engine.begin() as conn:
            conn.execute(DropSchema(name, cascade=True))
        engine.dispose()
