"""Каталог, регистрация и вход."""
import re
from flask import Blueprint, abort, flash, redirect, render_template, request
from flask_login import current_user, login_required

from .models import Plan, Technique, User, db
from .security import audit, encrypt, end_session, hash_new_password, password_matches, start_session

public = Blueprint("public", __name__)


@public.get("/")
def index():
    return render_template("index.html", techniques=Technique.query.filter_by(
        active=True).order_by(Technique.id).limit(3).all())


@public.get("/catalog")
def catalog():
    return render_template("catalog.html",
                           techniques=Technique.query.filter_by(active=True).order_by(Technique.id).all(),
                           plans=Plan.query.filter_by(active=True).order_by(Plan.price).all())


@public.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect("/dashboard")
    if request.method == "POST":
        name = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        if not re.fullmatch(r"[a-z0-9._-]{3,40}", name):
            abort(400, "Укажите от 3 до 40 латинских букв, цифр, точек, дефисов или подчёркиваний.")
        password_hash = hash_new_password(password)
        if phone and not re.fullmatch(r"\+?[0-9]{10,15}", phone):
            abort(400, "Укажите от 10 до 15 цифр номера телефона без пробелов.")
        if User.query.filter_by(username=name).first():
            abort(409, "Выберите другой логин.")
        user = User(username=name, role="client", password_hash=password_hash,
                    phone_encrypted=encrypt(phone) if phone else None)
        db.session.add(user)
        db.session.flush()
        audit("register", user.id, user_id=user.id)
        db.session.commit()
        flash("Профиль создан. Войдите с новым паролем.")
        return redirect("/login")
    return render_template("auth.html", register=True)


@public.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect("/dashboard")
    if request.method == "POST":
        name = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        # Сброс пароля должен отозвать и сеанс, создаваемый при одновременном входе.
        user = User.query.filter_by(username=name).with_for_update(read=True).first() if len(name) <= 40 else None
        if len(password) > 128 or not password_matches(user, password) or not user.active:
            audit("login", outcome="denied", user_id=user.id if user else None)
            db.session.commit()
            return render_template("auth.html", error="Проверьте логин и пароль."), 401
        start_session(user)
        audit("login")
        db.session.commit()
        return redirect("/dashboard")
    return render_template("auth.html")


@public.post("/logout")
@login_required
def logout():
    audit("logout")
    end_session()
    db.session.commit()
    return redirect("/")
