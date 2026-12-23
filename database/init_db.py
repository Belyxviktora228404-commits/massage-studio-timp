"""Неразрушающее создание таблиц в предварительно созданной базе."""
from application import create_app, db
from application.models import Role


def initialize():
    db.create_all()
    for name in ("client", "employee", "admin"):
        if not db.session.get(Role, name):
            db.session.add(Role(name=name))
    db.session.commit()


if __name__ == "__main__":
    with create_app().app_context():
        initialize()
        print("Таблицы и роли подготовлены.")
