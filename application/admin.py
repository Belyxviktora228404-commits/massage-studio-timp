"""Управление студией. Содержимое клиентской анкеты здесь не запрашивается."""
from flask import Blueprint, abort, request, render_template
from sqlalchemy import func
from .helpers import fetch, instant, line, number
from .models import (
    Appointment, AuditEvent, Contraindication, Employee, EmployeeTechnique, Plan, Session, Shift,
    Subscription, SubscriptionEvent, Technique, User, db, now,
)
from .security import allowed, hash_new_password
from .visits import agenda, done

admin = Blueprint("admin", __name__, url_prefix="/admin")


@admin.get("")
@allowed("admin")
def index():
    return agenda(Appointment.query)


@admin.get("/users")
@allowed("admin")
def users():
    return render_template("users.html", rows=User.query.order_by(User.id).paginate(per_page=20))


@admin.post("/users/<int:id>/reset-password")
@allowed("admin")
def reset_password(id):
    user = fetch(User, id, lock=True)
    if user.role == "admin":
        abort(403)
    password = request.form.get("password", "")
    if password != request.form.get("confirmation"):
        abort(400, "Пароли не совпадают.")
    user.password_hash = hash_new_password(password)
    Session.query.filter_by(user_id=id, revoked_at=None).update({"revoked_at": now()})
    return done("user.password.reset", id, f"Пароль для {user.username} изменён. Прежние сеансы завершены.",
                "/admin/users")


@admin.post("/users/<int:id>")
@allowed("admin")
def update_user(id):
    user = fetch(User, id, lock=True)
    if user.role == "admin":
        abort(403)
    if "active" in request.form:
        user.active = bool(number("active", 0, 1))
        event = "user.enable" if user.active else "user.disable"
    else:
        role = request.form.get("role")
        if role not in ("client", "employee"):
            abort(403)
        if user.role == role:
            abort(409)
        if role == "employee":
            if (Appointment.query.filter_by(client_id=id).first() or
                    Subscription.query.filter_by(client_id=id).first() or
                    db.session.query(Contraindication.client_id).filter_by(client_id=id).first()):
                abort(409, "Создайте отдельный профиль для сотрудника.")
            attach_employee(user)
        else:
            employee = Employee.query.filter_by(user_id=id).one()
            if Shift.query.filter_by(employee_id=employee.id).first():
                abort(409, "У сотрудника есть смены. Можно отключить учётную запись.")
            EmployeeTechnique.query.filter_by(employee_id=employee.id).delete()
            db.session.delete(employee)
        user.role = role
        event = "user.role." + role
    Session.query.filter_by(user_id=id, revoked_at=None).update({"revoked_at": now()})
    return done(event, id, "Права обновлены, прежние сеансы отозваны.", "/admin/users")


def attach_employee(user):
    worker = Employee(user_id=user.id, name=user.username)
    db.session.add(worker)
    db.session.flush()
    for tech in Technique.query.all():
        db.session.add(EmployeeTechnique(employee_id=worker.id, technique_id=tech.id))


@admin.route("/schedule", methods=["GET", "POST"])
@allowed("admin")
def schedule():
    if request.method == "POST":
        worker = fetch(Employee, number("employee_id"), lock=True)
        start, end = instant("starts_at"), instant("ends_at")
        if not worker.user.active or start <= now() or start >= end or start.date() != end.date():
            abort(400, "Задайте будущую смену в пределах одного дня.")
        if Shift.query.filter(Shift.employee_id == worker.id, Shift.starts_at < end,
                              Shift.ends_at > start).first():
            abort(409, "У мастера уже есть смена в это время.")
        row = Shift(employee_id=worker.id, starts_at=start, ends_at=end)
        db.session.add(row)
        db.session.flush()
        return done("shift.create", row.id, "Смена добавлена.", "/admin/schedule")
    rows = Shift.query.filter(Shift.ends_at > now()).order_by(
        Shift.starts_at, Shift.id).paginate(per_page=20)
    workers = Employee.query.join(User).filter(User.active).order_by(Employee.name).all()
    return render_template("schedule.html", rows=rows, workers=workers)


@admin.post("/schedule/<int:id>/delete")
@allowed("admin")
def delete_shift(id):
    row = fetch(Shift, id, lock=True)
    if row.starts_at <= now() or Appointment.query.filter_by(shift_id=id).first():
        abort(409, "Удалить можно только будущую смену без записей.")
    db.session.delete(row)
    return done("shift.delete", id, "Смена удалена.", "/admin/schedule")


@admin.get("/catalog")
@allowed("admin")
def catalog():
    return render_template("manage.html", techniques=Technique.query.order_by(Technique.id).all(),
                           plans=Plan.query.order_by(Plan.id).all())


@admin.post("/techniques")
@admin.post("/techniques/<int:id>")
@admin.post("/plans")
@admin.post("/plans/<int:id>")
@allowed("admin")
def edit_catalog(id=None):
    kind = request.path.split("/")[2]
    model = Technique if kind == "techniques" else Plan
    row = fetch(model, id, lock=True) if id is not None else model()
    if id and "active" in request.form:
        row.active = bool(number("active", 0, 1))
    else:
        row.name, row.price = line("name", 80), number("price")
        if model is Technique:
            row.description = line("description", 320)
            row.duration = number("duration", 15, 120)
            if row.duration % 15:
                abort(400)
        else:
            row.visits, row.days = number("visits", 1, 1000), number("days", 1, 3650)
    if id is None:
        db.session.add(row)
        db.session.flush()
        if model is Technique:
            for worker in Employee.query.all():
                db.session.add(EmployeeTechnique(employee_id=worker.id, technique_id=row.id))
    return done(kind + (".edit" if id else ".create"), row.id,
                "Каталог обновлён.", "/admin/catalog")


@admin.get("/subscriptions")
@allowed("admin")
def subscriptions():
    rows = Subscription.query.order_by(Subscription.expires_at.desc(),
                                       Subscription.id.desc()).paginate(per_page=15)
    return render_template("subscriptions.html", rows=rows)


@admin.post("/subscriptions/<int:id>")
@allowed("admin")
def adjust(id):
    row = fetch(Subscription, id, lock=True)
    delta = number("delta", -1000, 1000)
    if not delta:
        abort(400)
    if row.available + delta < 0:
        abort(409, "Нельзя списать больше доступного остатка.")
    row.remaining += delta
    db.session.add(SubscriptionEvent(subscription_id=id, action="adjust", delta=delta))
    return done("subscription.adjust", id, "Остаток изменён.", "/admin/subscriptions")


@admin.get("/audit")
@allowed("admin")
def audit_log():
    rows = AuditEvent.query.order_by(AuditEvent.id.desc()).paginate(per_page=30)
    return render_template("audit.html", rows=rows)


@admin.get("/stats")
@allowed("admin")
def stats():
    counts = dict(db.session.query(Appointment.status, func.count()).group_by(Appointment.status))
    popular = db.session.query(Technique.name, func.count(Appointment.id).label("total")).join(
        Appointment, Appointment.technique_id == Technique.id).filter(
        Appointment.status == "completed").group_by(Technique.name).order_by(
        func.count(Appointment.id).desc()).all()
    return render_template("stats.html", counts=counts, popular=popular)
