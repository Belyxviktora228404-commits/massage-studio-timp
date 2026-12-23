"""Проверки входных полей и общие операции с данными."""
from datetime import datetime
from flask import abort, request
from .models import db


def number(field, minimum=1, maximum=2**31 - 1):
    value = request.form.get(field, type=int)
    if value is None or not minimum <= value <= maximum:
        abort(400)
    return value


def line(field, limit):
    value = request.form.get(field, "").strip()
    if not 1 <= len(value) <= limit or "\x00" in value:
        abort(400)
    return value


def instant(field):
    try:
        value = datetime.fromisoformat(request.form.get(field, ""))
    except ValueError:
        abort(400)
    if (value.tzinfo or value.second or value.microsecond or value.minute % 15
            or not 2000 <= value.year < 2100):
        abort(400, "Используйте местное время с шагом в 15 минут.")
    return value


def fetch(model, key, *, lock=False):
    if not 0 < key < 2**31:
        abort(404)
    item = db.session.get(model, key, with_for_update=lock, populate_existing=lock)
    if not item:
        abort(404)
    return item
