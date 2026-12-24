"""Общие проверки прав, кодирование полей, аудит и отзыв сеансов."""
from functools import wraps
from hashlib import sha256
from secrets import token_urlsafe
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from cryptography.fernet import Fernet
from flask import abort, current_app, session
from flask_login import current_user, login_required, login_user, logout_user

from .models import AuditEvent, Session, User, db, now

hasher = PasswordHasher()
_dummy_hash = hasher.hash(token_urlsafe())


def hash_new_password(password):
    if not 8 <= len(password) <= 128 or not password.strip():
        abort(400, "Пароль должен содержать от 8 до 128 символов.")
    return hasher.hash(password)


def password_matches(user, candidate):
    try:
        # Даже при отсутствии логина выполняем проверку Argon2.
        return hasher.verify(user.password_hash if user else _dummy_hash, candidate) and bool(user)
    except (VerificationError, InvalidHashError):
        return False


def encrypt(value):
    return Fernet(current_app.config["FERNET_KEY"]).encrypt(value.encode())


def decrypt(value):
    return Fernet(current_app.config["FERNET_KEY"]).decrypt(value).decode()


def digest(token):
    return sha256(token.encode()).hexdigest()


def start_session(user):
    session.clear()
    login_user(user)
    session.permanent = True
    session["sid"] = token_urlsafe(32)
    db.session.add(Session(user_id=user.id, token_hash=digest(session["sid"]),
                           expires_at=now() + timedelta(hours=8)))


def tracked_session():
    return Session.query.filter_by(token_hash=digest(session.get("sid", ""))).first()


def load_user(identifier):
    record = tracked_session()
    if (record and str(record.user_id) == identifier and not record.revoked_at
            and record.expires_at > now()):
        user = db.session.get(User, record.user_id)
        if user and user.active:
            return user
    session.clear()
    return None


def end_session():
    record = tracked_session()
    if record:
        record.revoked_at = now()
    logout_user()
    session.clear()


def audit(action, object_id=None, outcome="ok", user_id=None):
    if user_id is None and current_user.is_authenticated:
        user_id = current_user.id
    db.session.add(AuditEvent(user_id=user_id, action=action,
                              object_id=object_id, outcome=outcome))


def allowed(*roles):
    def decorate(view):
        @wraps(view)
        @login_required
        def check(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return check
    return decorate
