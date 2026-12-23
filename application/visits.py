"""Кабинеты, свободное время и операции с абонементами."""
from datetime import date, datetime, time, timedelta
from flask import Blueprint, abort, flash, redirect, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import or_

from .helpers import fetch, instant, number
from .models import (
    ACTIVE, Appointment, Contraindication, Employee, EmployeeTechnique, Plan,
    Shift, Subscription, SubscriptionEvent, Technique, User, db, now,
)
from .security import allowed, audit, decrypt, encrypt

visits = Blueprint("visits", __name__)


def done(action, key, message, url="/dashboard"):
    audit(action, key)
    db.session.commit()
    flash(message)
    return redirect(url)


def employee():
    return Employee.query.filter_by(user_id=current_user.id).first_or_404()


def agenda(query):
    rows = query.order_by(Appointment.status.in_(ACTIVE).desc(),
                          db.case((Appointment.status.in_(ACTIVE), Appointment.starts_at)),
                          Appointment.starts_at.desc(), Appointment.id).paginate(per_page=15)
    return render_template("agenda.html", rows=rows)


@visits.get("/dashboard")
@login_required
def dashboard():
    if current_user.role == "admin":
        return redirect("/admin")
    if current_user.role == "employee":
        return redirect("/staff")
    return agenda(Appointment.query.filter_by(client_id=current_user.id))


@visits.get("/staff")
@allowed("employee")
def staff():
    return agenda(Appointment.query.join(Shift).filter(Shift.employee_id == employee().id))


@visits.get("/staff/shifts")
@allowed("employee")
def shifts():
    rows = Shift.query.filter_by(employee_id=employee().id).filter(
        Shift.ends_at > now()).order_by(Shift.starts_at).paginate(per_page=20)
    return render_template("schedule.html", rows=rows)


def show_health(key, visit=None):
    info = db.session.get(Contraindication, key)
    value = decrypt(info.ciphertext) if info else ""
    audit("health.read", visit.id if visit else key)
    db.session.commit()
    return render_template("health.html", value=value, visit=visit)


@visits.route("/health", methods=["GET", "POST"])
@allowed("client")
def health():
    key = current_user.id
    if request.method == "GET":
        return show_health(key)
    value = request.form["text"].strip()
    if len(value) > 1000 or "\x00" in value:
        abort(400)
    info = db.session.get(Contraindication, key)
    if value:
        db.session.merge(Contraindication(client_id=key, ciphertext=encrypt(value)))
    elif info:
        db.session.delete(info)
    return done("health.update" if value else "health.delete", key,
                "Анкета сохранена." if value else "Анкета удалена.", "/health")


@visits.get("/appointments/<int:id>/health")
@allowed("employee")
def read_health(id):
    visit = fetch(Appointment, id, lock=True)
    if visit.status not in ACTIVE or visit.shift.employee_id != employee().id:
        abort(403)
    return show_health(visit.client_id, visit)


@visits.route("/subscriptions", methods=["GET", "POST"])
@allowed("client")
def subscriptions():
    if request.method == "POST":
        plan = fetch(Plan, number("plan_id"), lock=True)
        if not plan.active:
            abort(409)
        stamp = now()
        sub = Subscription(client_id=current_user.id, plan_id=plan.id, price=plan.price,
                           purchased_at=stamp, remaining=plan.visits,
                           expires_at=stamp + timedelta(days=plan.days))
        db.session.add(sub)
        db.session.flush()
        db.session.add(SubscriptionEvent(subscription_id=sub.id, action="purchase",
                                         delta=plan.visits))
        return done("purchase", sub.id, "Абонемент оформлен.", "/subscriptions")
    rows = Subscription.query.filter_by(client_id=current_user.id).order_by(
        Subscription.id.desc()).paginate(per_page=12)
    events = SubscriptionEvent.query.filter(SubscriptionEvent.subscription_id.in_(
        [s.id for s in rows.items])).order_by(SubscriptionEvent.id.desc()).all()
    return render_template("subscriptions.html", rows=rows, events=events)


def overlaps(start, end, shift_id, client_id):
    return Appointment.query.filter(
        Appointment.status != "cancelled", Appointment.starts_at < end,
        Appointment.ends_at > start, or_(Appointment.shift_id == shift_id,
                                        Appointment.client_id == client_id))


@visits.get("/book")
@allowed("client")
def calendar():
    techniques = Technique.query.filter_by(active=True).order_by(Technique.id).all()
    selected = request.args.get("technique_id", type=int)
    tech = next((t for t in techniques if t.id == selected), techniques[0] if techniques else None)
    if not tech:
        abort(409, "Пока нет доступных техник.")
    try:
        day = date.fromisoformat(request.args.get("date", str(now().date() + timedelta(days=1))))
    except ValueError:
        abort(400)
    if not 2000 <= day.year < 2100:
        abort(400)
    start = datetime.combine(day, time())
    end = start + timedelta(days=1)
    shifts = Shift.query.join(Employee).join(User).join(
        EmployeeTechnique, EmployeeTechnique.employee_id == Employee.id).filter(
        EmployeeTechnique.technique_id == tech.id, User.active, User.role == "employee",
        Shift.starts_at >= start, Shift.starts_at < end).order_by(Shift.starts_at, Shift.id)
    slots = {}
    for shift in shifts:
        occupied = overlaps(start, end, shift.id, current_user.id).all()
        point = shift.starts_at
        duration = timedelta(minutes=tech.duration)
        choices = []
        while point + duration <= shift.ends_at:
            if point > now() and not any(a.starts_at < point + duration and a.ends_at > point
                                         for a in occupied):
                choices.append(point)
            point += timedelta(minutes=15)
        if choices:
            slots[shift] = choices
    subs = Subscription.query.filter(Subscription.client_id == current_user.id,
        Subscription.remaining > Subscription.reserved, Subscription.expires_at > start).all()
    return render_template("book.html", tech=tech, techniques=techniques, day=day,
                           week=[day + timedelta(days=n) for n in range(7)],
                           slots=slots, subs=subs, today=now().date())


@visits.post("/book")
@allowed("client")
def book():
    # Блокируем и клиента, и смену до фиксации, даже при разных техниках.
    owner = fetch(User, current_user.id, lock=True)
    if not owner.active or owner.role != "client":
        abort(403)
    shift = fetch(Shift, number("shift_id"), lock=True)
    tech = fetch(Technique, number("technique_id"), lock=True)
    start = instant("starts_at")
    end = start + timedelta(minutes=tech.duration)
    if not tech.active or not shift.employee.user.active or not db.session.get(
            EmployeeTechnique, (shift.employee_id, tech.id)):
        abort(409, "Эта техника у мастера недоступна.")
    if start <= now() or start < shift.starts_at or end > shift.ends_at:
        abort(400, "Выберите будущее время в пределах смены.")
    if overlaps(start, end, shift.id, owner.id).first():
        abort(409, "Это время уже занято. Выберите другой сеанс.")
    sub = None
    if request.form.get("subscription_id"):
        sub = fetch(Subscription, number("subscription_id"), lock=True)
        if sub.client_id != owner.id:
            abort(403)
        if sub.expires_at < end or not sub.available:
            abort(409, "Недостаточно посещений или истёк срок абонемента.")
        sub.reserved += 1
    item = Appointment(client_id=owner.id, shift_id=shift.id, technique_id=tech.id,
                       starts_at=start, ends_at=end, price=tech.price,
                       subscription_id=sub.id if sub else None)
    db.session.add(item)
    db.session.flush()
    if sub:
        db.session.add(SubscriptionEvent(subscription_id=sub.id,
                                         appointment_id=item.id, action="reserve"))
    return done("book", item.id, "Запись создана.")


@visits.post("/appointments/<int:id>/status")
@allowed("client", "employee", "admin")
def status(id):
    item = fetch(Appointment, id, lock=True)
    target = request.form.get("status")
    if target not in ("clarify", "completed", "cancelled"):
        abort(400)
    if current_user.role == "employee":
        if item.shift.employee_id != employee().id:
            abort(403)
    elif target != "cancelled" or (current_user.role == "client" and item.client_id != current_user.id):
        abort(403)
    if item.status not in ACTIVE or item.status == target:
        abort(409)
    item.status = target
    if item.subscription_id and target != "clarify":
        sub = fetch(Subscription, item.subscription_id, lock=True)
        spent = int(target == "completed")
        sub.reserved -= 1
        sub.remaining -= spent
        db.session.add(SubscriptionEvent(subscription_id=sub.id, appointment_id=id,
                        action="spend" if spent else "release", delta=-spent))
    return done("appointment." + target, id, "Статус записи изменён.")
