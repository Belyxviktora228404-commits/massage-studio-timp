"""Экспорт DDL и словаря из актуальных моделей, без подключения к БД."""
from pathlib import Path
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable
from application.models import db

ROOT = Path(__file__).parent
DIALECT = postgresql.dialect(paramstyle="named")
TABLES = {
    "roles": "Справочник ролей",
    "users": "Учётные записи",
    "employees": "Мастера",
    "techniques": "Техники массажа",
    "employee_techniques": "Допуск мастера к технике",
    "shifts": "Рабочие смены",
    "plans": "Тарифы",
    "subscriptions": "Абонементы клиентов",
    "appointments": "Записи на массаж",
    "subscription_events": "Операции по абонементу",
    "contraindications": "Конфиденциальная анкета",
    "sessions": "Сеансы входа",
    "audit_events": "Журнал действий",
}
FIELDS = {
    "id": "Числовой идентификатор строки",
    "name": "Название или отображаемое имя",
    "username": "Уникальный логин, нижний регистр",
    "role": "Роль доступа",
    "password_hash": "Строка Argon2id с параметрами и индивидуальной солью",
    "phone_encrypted": "Телефон, шифротекст Fernet",
    "active": "Доступность учётной записи, техники или тарифа",
    "user_id": "Учётная запись пользователя",
    "employee_id": "Мастер",
    "client_id": "Владелец данных, клиент",
    "technique_id": "Выбранная техника",
    "description": "Описание техники",
    "duration": "Минуты от 15 до 120 с шагом 15",
    "price": "Положительная цена в рублях. В записи и абонементе фиксируется при оформлении",
    "starts_at": "Начало интервала включительно",
    "ends_at": "Конец интервала, граница не включена",
    "visits": "Число посещений в тарифе",
    "days": "Срок тарифа в днях",
    "plan_id": "Тариф при покупке",
    "purchased_at": "Время покупки",
    "expires_at": "Окончание срока действия",
    "remaining": "Остаток с учётом зарезервированных посещений",
    "reserved": "Число посещений под активные записи",
    "shift_id": "Смена назначенного мастера",
    "subscription_id": "Абонемент. В записи NULL при разовой оплате",
    "status": "booked — запись, clarify — уточнение, completed — завершена, cancelled — отменена",
    "appointment_id": "Связанный сеанс массажа",
    "action": "Код операции",
    "delta": "Изменение остатка со знаком. При резерве и его возврате равно нулю",
    "created_at": "Время события",
    "ciphertext": "Сведения о противопоказаниях, шифротекст Fernet",
    "token_hash": "SHA-256 случайного идентификатора сессии, 64 шестнадцатеричные цифры",
    "revoked_at": "Момент отзыва, NULL до отзыва",
    "object_id": "Идентификатор объекта, его тип определяется действием",
    "outcome": "ok — успех, denied — отказ, error — ошибка",
}


def export():
    ddl = ["-- PostgreSQL. Для пустой схемы. Сгенерировано python -m database.export_schema"]
    docs = ["# Словарь данных студии «Тише»", "",
            "Время хранится в московском часовом поясе без метки зоны. "
            "PK обозначает первичный ключ, FK — внешний. Значения по умолчанию задаёт ORM. "
            "Связанные строки защищены стандартным NO ACTION. Услуги и тарифы архивируются, "
            "учётные записи блокируются. Внешние ключи и индексы приведены в [schema.sql](schema.sql).", "",
            "Логины и связи с записями доступны по роли. Хеши паролей и токенов не выводятся. "
            "Телефон и анкета шифруются до записи. Ключ хранится вне базы. "
            "Содержимое анкеты видят клиент и назначенный мастер при активной записи.", ""]
    for table in db.metadata.sorted_tables:
        statements = [CreateTable(table)]
        statements.extend(CreateIndex(idx) for idx in sorted(table.indexes, key=lambda x: x.name))
        ddl.extend(str(stmt.compile(dialect=DIALECT)).strip() + ";" for stmt in statements)
        docs.extend([f"## {table.name} — {TABLES[table.name]}", "",
                     "| Поле | Тип | NULL | Ключ | Содержание |", "|---|---|---|---|---|"])
        for col in table.columns:
            keys = ["PK"] if col.primary_key else []
            keys += sorted("FK → " + f.target_fullname for f in col.foreign_keys)
            if col.unique:
                keys.append("UNIQUE")
            kind = col.type.compile(dialect=DIALECT)
            docs.append(f"| {col.name} | {kind} | {'да' if col.nullable else 'нет'} | "
                        f"{', '.join(keys) or '—'} | {FIELDS[col.name]} |")
        docs.append("")
    (ROOT / "schema.sql").write_text("\n\n".join(ddl) + "\n", encoding="utf-8")
    (ROOT / "dictionary.md").write_text("\n".join(docs), encoding="utf-8")


if __name__ == "__main__":
    export()

