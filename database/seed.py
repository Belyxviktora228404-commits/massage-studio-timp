"""Демо-данные. python -m database.seed [--date YYYY-MM-DD]"""
import argparse
from datetime import date, datetime, time, timedelta
from random import Random
from secrets import token_urlsafe

from flask import current_app
from application import create_app, db
from application.models import (
    ACTIVE, Appointment, Contraindication, Employee, EmployeeTechnique, Plan,
    Shift, Subscription, SubscriptionEvent, Technique, User, now,
)
from application.security import encrypt, hasher
from .init_db import initialize

TECHNIQUES = [
    ("Классический", "Плавные движения от плеч до стоп. Спокойный ритм для первого знакомства.", 60, 2600),
    ("Шея и плечи", "Короткий сеанс с акцентом на воротниковую зону и верхнюю часть спины.", 30, 1700),
    ("Спортивный", "Динамичная работа с крупными группами мышц. Интенсивность выбираете вы.", 60, 3000),
    ("Массаж стоп", "Мягкая проработка стоп и голеней. Можно выбрать сеанс без масла.", 30, 1600),
    ("Расслабляющий", "Размеренные движения в спокойной обстановке. Больше времени для отдыха.", 75, 3200),
    ("Массаж спины", "Внимание к пояснице, области лопаток и плечам. Сила нажатия по запросу.", 45, 2200),
]


def seed(anchor=None):
    anchor = anchor or now().date()
    rng = Random(51026)
    initialize()
    if User.query.first() or Technique.query.first():
        print("База уже содержит данные. Ничего не добавлено.")
        return
    password = current_app.config["DEMO_PASSWORD"]
    if not password:
        raise RuntimeError("Нужен DEMO_PASSWORD")

    def add(model, **kwargs):
        row = model(**kwargs)
        db.session.add(row)
        db.session.flush()
        return row

    users = []
    for username, role in (("client", "client"), ("client2", "client"),
                           ("staff", "employee"), ("staff2", "employee"),
                           ("admin", "admin"), ("staff3", "employee"), ("staff4", "employee")):
        users.append(add(User, username=username, role=role, password_hash=hasher.hash(password)))
    users[0].phone_encrypted = encrypt("+70000000001")
    add(Contraindication, client_id=users[0].id,
        ciphertext=encrypt("Демонстрационная анкета. Чувствительность к ароматическим маслам."))
    staff = [add(Employee, user_id=user.id, name=name) for user, name in
             zip((users[2], users[3], users[5], users[6]), ("Алина", "Михаил", "Вера", "Артём"))]
    techniques = [add(Technique, name=n, description=d, duration=m, price=p)
                  for n, d, m, p in TECHNIQUES]
    for employee in staff:
        for tech in techniques:
            db.session.add(EmployeeTechnique(employee_id=employee.id, technique_id=tech.id))
    plans = [add(Plan, name=name, visits=count, days=days, price=price)
             for name, count, days, price in (("Знакомство", 3, 30, 6300),
                                              ("Ритм", 5, 60, 10000), ("Гармония", 10, 90, 18000))]

    def buy(client, plan, stamp):
        sub = add(Subscription, client_id=client.id, plan_id=plan.id, purchased_at=stamp,
                  expires_at=stamp + timedelta(days=plan.days), price=plan.price,
                  remaining=plan.visits, reserved=0)
        db.session.add(SubscriptionEvent(subscription_id=sub.id, action="purchase",
                                         created_at=stamp, delta=plan.visits))
        return sub

    def add_shift(employee, day):
        start = datetime.combine(day, time(9))
        return add(Shift, employee_id=employee.id, starts_at=start, ends_at=start + timedelta(hours=10))

    def visit(client, shift, tech, minutes, status, sub=None):
        start = shift.starts_at + timedelta(minutes=minutes)
        end = start + timedelta(minutes=tech.duration)
        item = add(Appointment, client_id=client.id, shift_id=shift.id, technique_id=tech.id,
                   starts_at=start, ends_at=end, price=tech.price, status=status,
                   subscription_id=sub.id if sub else None)
        if sub:
            db.session.add(SubscriptionEvent(subscription_id=sub.id, appointment_id=item.id,
                                             action="reserve", created_at=start - timedelta(hours=2)))
            if status in ACTIVE:
                sub.reserved += 1
            else:
                spent = int(status == "completed")
                sub.remaining -= spent
                db.session.add(SubscriptionEvent(subscription_id=sub.id, appointment_id=item.id,
                                                 action="spend" if spent else "release",
                                                 created_at=end, delta=-spent))

    demo = buy(users[0], plans[1], datetime.combine(anchor - timedelta(days=2), time(12)))
    for offset in range(1, 15):
        for i, employee in enumerate(staff):
            shift = add_shift(employee, anchor + timedelta(days=offset))
            if offset == 1 and i == 0:
                visit(users[0], shift, techniques[0], 120, "booked", demo)
            if offset == 1 and i == 1:
                visit(users[1], shift, techniques[2], 300, "booked")
    # Исторические клиенты не имеют известного пароля. У каждого независимая соль.
    clients = [add(User, username=f"guest{i:03}", role="client", active=False,
                   password_hash=hasher.hash(token_urlsafe())) for i in range(1, 101)]
    balances = {}
    regular = [anchor - timedelta(days=i) for i in range(270, 0, -1)
               if (anchor - timedelta(days=i)).weekday() != 6]
    for day in regular:
        visitors = rng.sample(clients, 24)
        for i, employee in enumerate(staff):
            shift = add_shift(employee, day)
            for slot in range(6):
                client = visitors.pop()
                if i == 0 and slot == 0 and day in (regular[-1], regular[-8], regular[-16]):
                    client = users[0]
                sub = None
                if client != users[0] and client.id % 3 == 0:
                    sub = balances.get(client.id)
                    if not sub or not sub.available or sub.expires_at <= shift.ends_at:
                        sub = buy(client, rng.choice(plans), shift.starts_at - timedelta(days=1))
                        balances[client.id] = sub
                tech = rng.choices(techniques, (30, 13, 14, 8, 19, 16))[0]
                state = "cancelled" if rng.random() < 0.12 else "completed"
                visit(client, shift, tech, slot * 90, state, sub)
    db.session.commit()
    print(f"Опорная дата {anchor}. Записей на сеансы {Appointment.query.count()}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat)
    args = parser.parse_args()
    with create_app().app_context():
        seed(args.date)
