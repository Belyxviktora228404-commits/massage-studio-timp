"""Данные одной студии. Расписание хранится в местном времени Москвы."""
from datetime import datetime, timedelta, timezone

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
ACTIVE = ("booked", "clarify")


def now():
    return datetime.now(timezone(timedelta(hours=3))).replace(tzinfo=None)


class Role(db.Model):
    __tablename__ = "roles"
    name = db.Column(db.String(16), primary_key=True)


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), nullable=False, unique=True)
    role = db.Column(db.ForeignKey("roles.name"), nullable=False, index=True, default="client")
    password_hash = db.Column(db.String(255), nullable=False)
    phone_encrypted = db.deferred(db.Column(db.LargeBinary))
    active = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def is_active(self):
        return self.active


class Employee(db.Model):
    __tablename__ = "employees"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), nullable=False, unique=True)
    name = db.Column(db.String(60), nullable=False)
    user = db.relationship(User)


class Technique(db.Model):
    __tablename__ = "techniques"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    description = db.Column(db.String(320), nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Integer, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (
        db.CheckConstraint("price > 0 AND duration BETWEEN 15 AND 120 AND duration % 15 = 0"),
    )


class EmployeeTechnique(db.Model):
    __tablename__ = "employee_techniques"
    employee_id = db.Column(db.ForeignKey("employees.id"), primary_key=True)
    technique_id = db.Column(db.ForeignKey("techniques.id"), primary_key=True)


class Shift(db.Model):
    __tablename__ = "shifts"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.ForeignKey("employees.id"), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False, index=True)
    ends_at = db.Column(db.DateTime, nullable=False)
    employee = db.relationship(Employee)
    __table_args__ = (
        db.UniqueConstraint("employee_id", "starts_at"),
        db.CheckConstraint("ends_at > starts_at"),
    )


class Plan(db.Model):
    __tablename__ = "plans"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    visits = db.Column(db.Integer, nullable=False)
    days = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Integer, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (db.CheckConstraint("price > 0 AND visits > 0 AND days > 0"),)


class Subscription(db.Model):
    __tablename__ = "subscriptions"
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.ForeignKey("users.id"), nullable=False, index=True)
    plan_id = db.Column(db.ForeignKey("plans.id"), nullable=False)
    price = db.Column(db.Integer, nullable=False)
    purchased_at = db.Column(db.DateTime, nullable=False, default=now)
    expires_at = db.Column(db.DateTime, nullable=False)
    remaining = db.Column(db.Integer, nullable=False)
    reserved = db.Column(db.Integer, nullable=False, default=0)
    plan = db.relationship(Plan)
    client = db.relationship(User)
    __table_args__ = (
        db.CheckConstraint("price > 0 AND expires_at > purchased_at"),
        db.CheckConstraint("reserved >= 0 AND remaining >= reserved"),
        db.UniqueConstraint("id", "client_id"),
    )

    @property
    def available(self):
        return self.remaining - self.reserved


class Appointment(db.Model):
    __tablename__ = "appointments"
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    shift_id = db.Column(db.ForeignKey("shifts.id"), nullable=False, index=True)
    technique_id = db.Column(db.ForeignKey("techniques.id"), nullable=False, index=True)
    starts_at = db.Column(db.DateTime, nullable=False, index=True)
    ends_at = db.Column(db.DateTime, nullable=False)
    price = db.Column(db.Integer, nullable=False)
    subscription_id = db.Column(db.Integer, index=True)
    status = db.Column(db.String(16), nullable=False, default="booked")
    client = db.relationship(User)
    technique = db.relationship(Technique)
    shift = db.relationship(Shift)
    __table_args__ = (
        db.ForeignKeyConstraint(["subscription_id", "client_id"],
                                ["subscriptions.id", "subscriptions.client_id"]),
        db.CheckConstraint("price > 0 AND ends_at > starts_at"),
        db.CheckConstraint("status IN ('booked','clarify','completed','cancelled')"),
        db.Index("ix_client_time", "client_id", "starts_at"),
        db.Index("uq_shift_active_time", "shift_id", "starts_at", unique=True,
                 postgresql_where=db.text("status <> 'cancelled'")),
    )


class SubscriptionEvent(db.Model):
    __tablename__ = "subscription_events"
    id = db.Column(db.Integer, primary_key=True)
    subscription_id = db.Column(db.ForeignKey("subscriptions.id"), nullable=False, index=True)
    appointment_id = db.Column(db.ForeignKey("appointments.id"))
    action = db.Column(db.String(20), nullable=False)
    delta = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (db.UniqueConstraint("appointment_id", "action"),)


class Contraindication(db.Model):
    __tablename__ = "contraindications"
    client_id = db.Column(db.ForeignKey("users.id"), primary_key=True)
    ciphertext = db.Column(db.LargeBinary, nullable=False)


class Session(db.Model):
    __tablename__ = "sessions"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked_at = db.Column(db.DateTime)


class AuditEvent(db.Model):
    __tablename__ = "audit_events"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), index=True)
    action = db.Column(db.String(64), nullable=False)
    object_id = db.Column(db.Integer)
    outcome = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now, index=True)
    user = db.relationship(User)

