"""Синтетические клиенты, отдельная смена для каждого сценария."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from cryptography.fernet import Fernet
from sqlalchemy import text

from application.models import (Appointment, Contraindication, Shift, Subscription,
                                SubscriptionEvent, User, db, now)
from .helpers import login, post, register


def slot(app, day):
    with app.app_context():
        shift = Shift.query.filter_by(employee_id=1).filter(
            Shift.starts_at > now()).order_by(Shift.starts_at).offset(day - 1).first()
        return dict(shift_id=shift.id, technique_id=1,
                    starts_at=(shift.ends_at - timedelta(hours=1)).isoformat())


def buy(app, client, username):
    assert post(client, "/subscriptions", plan_id=1).status_code == 302
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        sub = Subscription.query.filter_by(client_id=user.id).one()
        assert sub.remaining == 3 and sub.available == 3
        return sub.id


def book(app, client, form):
    assert post(client, "/book", **form).status_code == 302
    with app.app_context():
        return Appointment.query.filter_by(shift_id=form["shift_id"], status="booked").one().id


def test_parallel(app, result):
    """Два клиента | Одновременно занять последний час одной смены | Одна запись, второй запрос получает конфликт"""
    form = slot(app, 2)
    barrier = Barrier(2, timeout=15)

    def send(client):
        from .helpers import csrf
        token = csrf(client)
        barrier.wait()
        return client.post("/book", data={**form, "csrf_token": token}).status_code

    clients = [login(app, user) for user in ("client", "client2")]
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(send, clients))
    assert codes == [302, 409]
    with app.app_context():
        assert Appointment.query.filter_by(shift_id=form["shift_id"]).count() == 1
    result(f"{codes}, занято одно окно")


def test_completion(app, result):
    """Клиент и сотрудник | Покупка, резерв, уточнение, завершение и повтор | Один расход, повтор отклонён"""
    client = register(app, "spender")
    staff = login(app, "staff")
    sub = buy(app, client, "spender")
    visit = book(app, client, dict(slot(app, 3), subscription_id=sub))
    url = f"/appointments/{visit}/status"
    with app.app_context():
        row = db.session.get(Subscription, sub)
        assert (row.remaining, row.reserved) == (3, 1)
    assert post(client, url, status="completed").status_code == 403
    assert post(staff, url, status="clarify").status_code == 302
    assert post(staff, url, status="completed").status_code == 302
    assert post(staff, url, status="completed").status_code == 409
    with app.app_context():
        row = db.session.get(Subscription, sub)
        assert (row.remaining, row.reserved) == (2, 0)
        assert SubscriptionEvent.query.filter_by(appointment_id=visit, action="spend").count() == 1
        assert db.session.get(Appointment, visit).status == "completed"
    result("Резерв 1 → 0, остаток 3 → 2, одно списание, повтор 409")


def test_cancel(app, result):
    """Два клиента | Попытка чужой отмены, отмена владельцем и новая запись | Отказ, возврат резерва, окно свободно"""
    client = register(app, "cancelme")
    other = login(app, "client2")
    sub = buy(app, client, "cancelme")
    form = slot(app, 4)
    visit = book(app, client, dict(form, subscription_id=sub))
    url = f"/appointments/{visit}/status"
    assert post(other, url, status="cancelled").status_code == 403
    with app.app_context():
        assert db.session.get(Subscription, sub).reserved == 1
        assert db.session.get(Appointment, visit).status == "booked"
    assert post(client, url, status="cancelled").status_code == 302
    with app.app_context():
        assert db.session.get(Subscription, sub).available == 3
        assert SubscriptionEvent.query.filter_by(appointment_id=visit, action="release").count() == 1
    assert book(app, other, form) != visit
    result("Чужая отмена 403, доступны 3 посещения, окно занято заново")


def test_sub_limits(app, result):
    """Клиент | Чужой, исчерпанный и просроченный абонементы | Все три записи отклонены"""
    client = register(app, "limits")
    sub = buy(app, client, "limits")
    form = dict(slot(app, 5), subscription_id=sub)
    assert post(login(app, "client2"), "/book", **form).status_code == 403
    with app.app_context():
        db.session.get(Subscription, sub).remaining = 0
        db.session.commit()
    assert post(client, "/book", **form).status_code == 409
    with app.app_context():
        row = db.session.get(Subscription, sub)
        row.remaining = 3
        row.purchased_at = now() - timedelta(days=31)
        row.expires_at = now() - timedelta(days=1)
        db.session.commit()
    assert post(client, "/book", **form).status_code == 409
    with app.app_context():
        assert not Appointment.query.filter_by(subscription_id=sub).first()
        assert db.session.get(Subscription, sub).reserved == 0
    result("403, 409, 409. Записей и резервов нет")


def test_health(app, result):
    """Клиенты, сотрудники, администратор | Анкета с HTML, чтение по назначению, отмена, удаление | Шифрование, экранирование, доступ только по активной записи"""
    marker = "<b>probe524</b>"
    client = register(app, "medical")
    staff = login(app, "staff")
    assert post(client, "/health", text=marker).status_code == 302
    with app.app_context():
        uid = User.query.filter_by(username="medical").one().id
        blob = db.session.get(Contraindication, uid).ciphertext
        assert b"probe524" not in blob
        assert Fernet(app.config["FERNET_KEY"]).decrypt(blob) == marker.encode()
    visit = book(app, client, slot(app, 6))
    url = f"/appointments/{visit}/health"
    for actor in ("staff2", "admin", "client2"):
        denied = login(app, actor).get(url)
        assert denied.status_code == 403 and "probe524" not in denied.text
    for page in (client.get("/health"), staff.get(url)):
        assert page.status_code == 200 and marker not in page.text
        assert "&lt;b&gt;probe524&lt;/b&gt;" in page.text
    assert post(client, f"/appointments/{visit}/status", status="cancelled").status_code == 302
    assert staff.get(url).status_code == 403
    assert post(client, "/health", text="").status_code == 302
    with app.app_context():
        assert db.session.get(Contraindication, uid) is None
        logs = db.session.scalars(text("select row_to_json(a)::text from audit_events a")).all()
        assert all("probe524" not in entry for entry in logs)
    result("Fernet, HTML экранирован, четыре отказа 403, в аудите текста нет, анкета удалена")
