"""Административные операции с контрольными запросами от других ролей."""
from datetime import timedelta

from application.models import (AuditEvent, Plan, Shift, Subscription, Technique,
                                User, db, now)
from .helpers import login, post, register


def test_access(app, result):
    """Три роли | Открыть разделы администратора, клиента и сотрудника | Для каждой страницы разрешена только своя роль"""
    pages = {
        "admin": ["/admin" + path for path in
                  ("", "/users", "/schedule", "/catalog", "/subscriptions", "/audit", "/stats")],
        "client": ["/health", "/subscriptions", "/book"],
        "staff": ["/staff", "/staff/shifts"]
    }
    for role in pages:
        client = login(app, role)
        for owner, urls in pages.items():
            for url in urls:
                code = client.get(url).status_code
                assert code == (200 if role == owner else 403), (role, url, code)
    result("12 разрешений и 24 отказа 403")


def test_roles(app, result):
    """Администратор | Попытка смены своей роли, назначение сотрудника и блокировка | Самоназначение запрещено, старые сеансы отозваны"""
    admin = login(app, "admin")
    client = register(app, "assignee")
    with app.app_context():
        uid = User.query.filter_by(username="assignee").one().id
        own = User.query.filter_by(username="admin").one().id
    url = f"/admin/users/{uid}"
    assert post(admin, f"/admin/users/{own}", role="employee").status_code == 403
    assert post(client, url, role="employee").status_code == 403
    assert post(admin, url, role="employee").status_code == 302
    assert "/login" in client.get("/health").location
    worker = login(app, "assignee")
    assert worker.get("/staff").status_code == 200
    assert post(admin, url, active=0).status_code == 302
    assert "/login" in worker.get("/staff").location
    assert post(app.test_client(), "/login", username="assignee",
                password=app.config["DEMO_PASSWORD"]).status_code == 401
    with app.app_context():
        assert db.session.get(User, own).role == "admin"
        assert AuditEvent.query.filter_by(object_id=uid, action="user.disable", outcome="ok").count() == 1
    result("Два отказа 403, два сеанса отозваны, вход 401, блокировка в аудите")


def test_schedule(app, result):
    """Администратор | Создать смену, добавить пересекающуюся, удалить свободную и занятую | Конфликт при пересечении и удалении занятой"""
    admin = login(app, "admin")
    start = (now() + timedelta(days=30)).replace(hour=10, minute=0, second=0, microsecond=0)
    data = dict(employee_id=1, starts_at=start.isoformat(), ends_at=(start + timedelta(hours=4)).isoformat())
    assert post(admin, "/admin/schedule", **data).status_code == 302
    data["starts_at"] = (start + timedelta(minutes=30)).isoformat()
    assert post(admin, "/admin/schedule", **data).status_code == 409
    with app.app_context():
        key = Shift.query.filter_by(employee_id=1, starts_at=start).one().id
    assert post(admin, f"/admin/schedule/{key}/delete").status_code == 302
    assert post(admin, "/admin/schedule/1/delete").status_code == 409
    with app.app_context():
        assert db.session.get(Shift, key) is None and db.session.get(Shift, 1)
    result("Создание и удаление 302, два конфликта 409")


def test_catalog(app, result):
    """Администратор | Добавить, изменить и архивировать услугу и тариф | До архива названия видны, после скрыты, история хранится"""
    admin = login(app, "admin")
    cases = [(Technique, "/admin/techniques", dict(name="Пробная услуга", description="Описание", duration=45)),
             (Plan, "/admin/plans", dict(name="Пробный тариф", visits=4, days=30))]
    for model, path, fields in cases:
        assert post(admin, path, **fields, price=1800).status_code == 302
        with app.app_context():
            key = model.query.filter_by(name=fields["name"]).one().id
        url = f"{path}/{key}"
        assert post(admin, url, **fields, price=1900).status_code == 302
        assert fields["name"] in admin.get("/catalog").text
        assert post(admin, url, active=0).status_code == 302
        assert fields["name"] not in admin.get("/catalog").text
        with app.app_context():
            row = db.session.get(model, key)
            assert not row.active and row.price == 1900
    result("Две позиции скрыты, новые цены сохранены в БД")


def test_adjust(app, result):
    """Клиент и администратор | Изменить остаток, включая попытку списать резерв | Только допустимая корректировка с аудитом"""
    url = "/admin/subscriptions/1"
    admin = login(app, "admin")
    assert post(login(app, "client"), url, delta=1).status_code == 403
    assert post(admin, url, delta=-5).status_code == 409
    assert post(admin, url, delta=1).status_code == 302
    with app.app_context():
        row = db.session.get(Subscription, 1)
        assert (row.remaining, row.reserved) == (6, 1)
        assert AuditEvent.query.filter_by(action="subscription.adjust", object_id=1, outcome="ok").count() == 1
    result("403, 409 и 302. Остаток 6, резерв 1, одно событие корректировки")


def test_password_reset(app, result):
    """Администратор | Сбросить пароль клиента | Старые сеансы и пароль недействительны, действие записано в журнал"""
    admin = login(app, "admin")
    first = register(app, "reset_client")
    second = login(app, "reset_client")
    with app.app_context():
        uid = User.query.filter_by(username="reset_client").one().id
        aid = User.query.filter_by(username="admin").one().id
        last_page = (User.query.count() + 19) // 20
    url = f"/admin/users/{uid}/reset-password"
    assert url in admin.get(f"/admin/users?page={last_page}").get_data(as_text=True)
    assert f"/admin/users/{aid}/reset-password" not in admin.get("/admin/users").get_data(as_text=True)
    password = "New-password-123"
    fields = dict(password=password, confirmation=password)
    assert admin.post(url, data=fields).status_code == 400
    for actor in (first, login(app, "staff")):
        assert post(actor, url, **fields).status_code == 403
    assert post(admin, f"/admin/users/{aid}/reset-password", **fields).status_code == 403
    for invalid in ("short", " " * 8, "a" * 129):
        assert post(admin, url, password=invalid, confirmation=invalid).status_code == 400
    assert post(admin, url, password=password, confirmation="different").status_code == 400
    assert first.get("/health").status_code == 200
    assert post(admin, url, **fields).location == "/admin/users"
    for client in (first, second):
        assert "/login" in client.get("/health").location
    assert post(first, "/login", username="reset_client", password=app.config["DEMO_PASSWORD"]).status_code == 401
    assert post(first, "/login", username="reset_client", password=password).status_code == 302
    assert first.get("/health").status_code == 200
    with app.app_context():
        assert db.session.get(User, uid).password_hash != password
        assert AuditEvent.query.filter_by(user_id=aid, object_id=uid, action="user.password.reset",
                                          outcome="ok").count() == 1
    result("Два сеанса завершены, старый пароль отклонён, новый принят, событие зарегистрировано")


def test_disabled_employee_reset(app, result):
    """Отключённый сотрудник | Сбросить пароль | Доступ закрыт до включения, роль сохранена"""
    admin = login(app, "admin")
    register(app, "reset_employee")
    with app.app_context():
        uid = User.query.filter_by(username="reset_employee").one().id
    url = f"/admin/users/{uid}"
    assert post(admin, url, role="employee").status_code == 302
    assert post(admin, url, active=0).status_code == 302
    password = "Employee-password-123"
    assert post(admin, url + "/reset-password", password=password, confirmation=password).status_code == 302
    client = app.test_client()
    assert post(client, "/login", username="reset_employee", password=password).status_code == 401
    assert post(admin, url, active=1).status_code == 302
    assert post(client, "/login", username="reset_employee", password=password).status_code == 302
    assert client.get("/staff").status_code == 200
    result("401 до включения, после включения доступен кабинет сотрудника")
