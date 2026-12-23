"""Вход, защита форм и контроль полномочий."""
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe

from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from sqlalchemy import text

from application.models import User, Session, AuditEvent, db, now
from .helpers import csrf, login, post, register


def test_guest(app, result):
    """Гость | Открыть каталог и закрытые страницы | Услуги видны, для кабинетов требуется вход"""
    guest = app.test_client()
    assert guest.get("/").status_code == 200
    catalog = guest.get("/catalog")
    assert catalog.status_code == 200 and "Классический" in catalog.text and "₽" in catalog.text
    for url in ("/dashboard", "/staff", "/admin", "/health", "/appointments/1/health"):
        response = guest.get(url)
        assert response.status_code == 302 and "/login" in response.location
    result("Каталог 200, возврат на вход по 5 адресам")


def test_registration(app, result):
    """Гость | Регистрация с телефоном и лишним полем роли, затем вход | Роль клиента, телефон защищён, админпанель закрыта"""
    phone = "+70000000023"
    client = register(app, "newclient", phone=phone, role="admin")
    assert client.get("/admin").status_code == 403
    with app.app_context():
        user = User.query.filter_by(username="newclient").one()
        assert user.role == "client" and phone.encode() not in user.phone_encrypted
        assert Fernet(app.config["FERNET_KEY"]).decrypt(user.phone_encrypted) == phone.encode()
    result("Создан клиент, телефон расшифрован тестовым ключом, /admin → 403")


def test_validation(app, result):
    """Гость | Короткий пароль, недопустимый логин, неверный телефон, дублирующий логин | Три ошибки формы, конфликт, без записи"""
    client = app.test_client()
    with app.app_context():
        count = User.query.count()
    fields = {"username": "checkform", "password": app.config["DEMO_PASSWORD"]}
    cases = [{"password": "x"}, {"username": "!"}, {"phone": "x"}, {"username": "CLIENT"}]
    codes = [post(client, "/register", **(fields | change)).status_code for change in cases]
    assert codes == [400, 400, 400, 409]
    with app.app_context():
        assert User.query.count() == count
    result(f"{codes}, число пользователей не изменилось")


def test_hash(app, result):
    """Клиенты | Зарегистрировать двух пользователей с одинаковым паролем, прочесть БД | Разные соли и хеши Argon2id, оба пароля проверяются"""
    names = ["saltcheck1", "saltcheck2"]
    password = app.config["DEMO_PASSWORD"]
    for username in names:
        assert post(app.test_client(), "/register", username=username, password=password).status_code == 302
    with app.app_context():
        rows = db.session.execute(text(
            "select password_hash from users where username in (:one, :two)"
        ), dict(one=names[0], two=names[1])).scalars().all()
        assert len(rows) == 2 and rows[0] != rows[1]
        assert rows[0].split("$")[4] != rows[1].split("$")[4]
        assert all(h.startswith("$argon2id$") and password not in h
                   and PasswordHasher().verify(h, password) for h in rows)
    result("Две разные соли, 2 из 2 хешей Argon2id подтверждены")


def test_failed_login(app, result):
    """Гость | Неверный пароль и логин с элементами SQL | HTTP 401, входа нет, оба отказа зарегистрированы"""
    client = app.test_client()
    with app.app_context():
        before = AuditEvent.query.filter_by(action="login", outcome="denied").count()
        count = User.query.count()
    for username in ("client", "client' OR '1'='1"):
        response = post(client, "/login", username=username, password=token_urlsafe())
        assert response.status_code == 401
        assert "/login" in client.get("/dashboard").location
    with app.app_context():
        assert User.query.count() == count
        assert AuditEvent.query.filter_by(action="login", outcome="denied").count() == before + 2
    result("Два отказа 401, две записи аудита, число пользователей прежнее")


def test_csrf(app, result):
    """Клиент | Выход без токена, с неверным и с чужим токеном | Каждый запрос отклонён, сессия действует"""
    client = login(app, "client2")
    token = csrf(app.test_client(), "/login")
    cases = [{}, {"csrf_token": "wrong"}, {"csrf_token": token}]
    codes = [client.post("/logout", data=data).status_code for data in cases]
    assert codes == [400, 400, 400]
    assert client.get("/health").status_code == 200
    assert post(client, "/logout").status_code == 302
    result(f"{codes}, кабинет доступен, выход с верным токеном успешен")


def test_cookie_and_headers(app, monkeypatch, result):
    """Гость | GET входа в профиле HTTPS | Secure, HttpOnly, SameSite, запрет кеширования и встраивания"""
    monkeypatch.setitem(app.config, "SESSION_COOKIE_SECURE", True)
    response = app.test_client().get("/login", base_url="https://localhost")
    cookie = response.headers["Set-Cookie"]
    assert all(value in cookie for value in ("Secure", "HttpOnly", "SameSite=Lax"))
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    csp = response.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "default-src 'self'" in csp
    result("Три флага cookie, no-store, nosniff, CSP")


def test_logout(app, result):
    """Клиент | Сохранить cookie, выйти, повторить запрос со старой cookie | Сеанс отозван, повторный вход обязателен"""
    client = login(app, "client")
    key = app.config["SESSION_COOKIE_NAME"]
    saved = client.get_cookie(key).value
    with client.session_transaction() as state:
        sid = state["sid"]
    digest = sha256(sid.encode()).hexdigest()
    with app.app_context():
        row = Session.query.filter_by(token_hash=digest).one()
        assert row.token_hash != sid and row.revoked_at is None
    assert post(client, "/logout").status_code == 302
    client.set_cookie(key, saved)
    assert "/login" in client.get("/health").location
    with app.app_context():
        assert Session.query.filter_by(token_hash=digest).one().revoked_at
    result("В БД хеш идентификатора и отметка отзыва, старая cookie → вход")


def test_expiration(app, result):
    """Клиент | Сдвинуть срок сессии в прошлое в тестовой схеме | Повторный запрос ведёт к входу"""
    client = login(app, "client")
    with client.session_transaction() as state:
        digest = sha256(state["sid"].encode()).hexdigest()
    with app.app_context():
        session = Session.query.filter_by(token_hash=digest).one()
        session.expires_at = now() - timedelta(seconds=2)
        db.session.commit()
    assert "/login" in client.get("/health").location
    result("Истекшая сессия → 302 на вход")
