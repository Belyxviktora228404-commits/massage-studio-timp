"""Фабрика Flask. Значения окружения процесса имеют приоритет над .env."""
import mimetypes
import os
from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken
from dotenv import dotenv_values
from flask import Flask, render_template, request
from flask_login import LoginManager
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from .models import ACTIVE, db, now
from .security import audit, load_user


def create_app(config=None):
    # Windows может сопоставить .js с text/plain, который блокируется при nosniff.
    mimetypes.add_type("text/javascript", ".js")
    env = {**dotenv_values(os.getenv("STUDIO_ENV", ".env"), encoding="utf-8-sig",
                           interpolate=False), **os.environ}
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=env.get("SECRET_KEY"), FERNET_KEY=env.get("FERNET_KEY"),
        DEMO_PASSWORD=env.get("DEMO_PASSWORD"),
        SQLALCHEMY_DATABASE_URI=env.get("DATABASE_URL"),
        SQLALCHEMY_ENGINE_OPTIONS={"hide_parameters": True},
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=env.get("SESSION_COOKIE_SECURE", "false").lower() in ("true", "1"),
        SESSION_REFRESH_EACH_REQUEST=False,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=64 * 1024,
    )
    app.config.update(config or {})
    key = app.config["SECRET_KEY"]
    if not key or key == app.config["FERNET_KEY"] or (not app.testing and len(key) < 32):
        raise RuntimeError("Нужен отдельный SECRET_KEY длиной от 32 символов")
    Fernet(app.config["FERNET_KEY"])
    db.init_app(app)
    login = LoginManager(app)
    login.user_loader(load_user)
    login.login_view = "public.login"
    login.login_message = "Войдите, чтобы продолжить."
    CSRFProtect(app)

    from .public import public
    from .visits import visits
    from .admin import admin
    for bp in (public, visits, admin):
        app.register_blueprint(bp)

    app.jinja_env.globals.update(
        roles={"client": "Клиент", "employee": "Сотрудник", "admin": "Администратор"},
        states={"booked": "Запланировано", "clarify": "Уточнить", "completed": "Завершено",
                "cancelled": "Отменено"},
        operations={"reserve": "Резерв", "spend": "Списание", "release": "Возврат резерва",
                    "purchase": "Покупка", "adjust": "Корректировка"},
        active_states=ACTIVE, now=now,
    )
    app.jinja_env.filters["rub"] = lambda value: f"{int(value):,}".replace(",", " ") + " ₽"
    app.jinja_env.filters["stamp"] = lambda value: value.strftime("%d.%m.%Y · %H:%M")

    @app.after_request
    def headers(response):
        response.headers.update({
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; "
                                       "base-uri 'none'; form-action 'self'; object-src 'none'",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
            "Referrer-Policy": "same-origin", "Cache-Control": "no-store",
        })
        return response

    @app.errorhandler(HTTPException)
    @app.errorhandler(IntegrityError)
    @app.errorhandler(InvalidToken)
    def reject(error):
        db.session.rollback()
        defaults = {400: "Проверьте заполнение формы.", 403: "Недостаточно прав",
                    404: "Страница не найдена", 409: "Данные изменились. Обновите страницу.",
                    413: "Слишком большой запрос", 500: "Данные временно недоступны"}
        code = getattr(error, "code", 500)
        message = None
        if isinstance(error, CSRFError):
            event = "csrf"
            message = "Форма устарела или отсутствует токен CSRF. Откройте страницу заново."
        else:
            event = (request.endpoint or "unknown")[:64]
            if isinstance(error, IntegrityError):
                code = 409
            elif isinstance(error, HTTPException) and "description" in vars(error) and code in (400,409):
                message = error.description
        if code in (400, 403, 409, 500):
            obj = (request.view_args or {}).get("id")
            audit(event, obj if isinstance(obj, int) and obj < 2**31 else None,
                  "denied" if code == 403 else "error")
            db.session.commit()
        return render_template("error.html", code=code,
                               message=message or defaults.get(code, "Запрос отклонён")), code

    return app

