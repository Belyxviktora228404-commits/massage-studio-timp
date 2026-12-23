"""Формирование протокола только по реально прошедшим проверкам."""
from datetime import datetime
from pathlib import Path
import platform

import pytest
from sqlalchemy import text

from application import db
from .sandbox import sandbox


def pytest_addoption(parser):
    parser.addoption("--protocol", action="store_true", help="Сохранить таблицу фактических результатов")


@pytest.fixture(scope="session")
def app():
    with sandbox() as instance:
        yield instance


@pytest.fixture
def result(request, app):
    with app.app_context():
        request.config.pg_version = db.session.scalar(text("show server_version")).split()[0]
    def record(actual):
        request.node.actual = str(actual)
    return record


def pytest_sessionstart(session):
    session.config.rows = []


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if report.when == "call" and report.passed and item.config.getoption("--protocol"):
        evidence = f"[{item.name}]({item.path.name})"
        item.config.rows.append(f"| {len(item.config.rows)+1} | {item.obj.__doc__} "
                                f"| {item.actual} | Пройден | {evidence} |")


def pytest_sessionfinish(session, exitstatus):
    cfg = session.config
    if not cfg.getoption("--protocol") or exitstatus or len(cfg.rows) != session.testscollected:
        return
    lines = [
        "# Протокол автоматизированных проверок",
        "",
        f"Дата и время завершения по часам компьютера — {datetime.now().astimezone():%d.%m.%Y %H:%M:%S %z}.",
        f"Среда — Python {platform.python_version()}, pytest {pytest.__version__}, "
        f"PostgreSQL {cfg.pg_version}. Пройдено {len(cfg.rows)} из {session.testscollected}.",
        "",
        "Условия — локальная тестовая БД, новая схема, синтетические данные. "
        "Запросы выполняет тестовый клиент Flask через маршруты приложения. "
        "Защита CSRF включена. При проверке Secure для тестового запроса указан HTTPS. "
        "Это проверка флага cookie, доверие к сертификату здесь не оценивается.",
        "",
        "| № | Роль | Условия и действие | Ожидание | Получено | Итог | Тест |",
        "|---|---|---|---|---|---|---|",
        *cfg.rows,
        "",
        "Запуск из корня проекта в виртуальном окружении — `python -m pytest tests -q --protocol`.",
    ]
    Path(__file__).with_name("protocol.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
