"""Проверки на уровне PostgreSQL, независимо от валидации форм."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from application import db


def test_constraints(app, result):
    """БД | Нарушить цену, длительность, остаток, внешний ключ и уникальность | Сервер отклоняет все пять операций"""
    cases = [
        ("update techniques set price=0 where id=1", "23514"),
        ("update techniques set duration=16 where id=1", "23514"),
        ("update subscriptions set reserved=remaining+1 where id=1", "23514"),
        ("update users set role='missing' where id=1", "23503"),
        ("update users set username='client' where id=2", "23505"),
    ]
    with app.app_context():
        for sql, expected in cases:
            with pytest.raises(IntegrityError) as error, db.session.begin_nested():
                db.session.execute(text(sql))
            assert error.value.orig.pgcode == expected
    result("SQLSTATE 23514 × 3, 23503, 23505. Изменения отменены")


def test_consistency(app, result):
    """БД | Сверить записи со сменами, техниками и резервами, проверить пересечения | Не менее 5000 сеансов, нет расхождений"""
    with app.app_context():
        def count(sql):
            return db.session.scalar(text(sql))
        total = count("select count(*) from appointments")
        assert total >= 5000
        assert count("""
            select count(*) from appointments a join shifts s on s.id=a.shift_id
            left join employee_techniques t on t.employee_id=s.employee_id
              and t.technique_id=a.technique_id
            where t.technique_id is null or a.starts_at<s.starts_at or a.ends_at>s.ends_at
        """) == 0
        assert count("""
            with windows as (
                select a.starts_at, lag(a.ends_at) over (
                    partition by s.employee_id order by a.starts_at) as staff_end,
                    lag(a.ends_at) over (partition by a.client_id order by a.starts_at) as client_end
                from appointments a join shifts s on s.id=a.shift_id where a.status!='cancelled'
            ) select count(*) from windows where starts_at<staff_end or starts_at<client_end
        """) == 0
        assert count("""
            select count(*) from (
                select s.id from subscriptions s left join appointments a on a.subscription_id=s.id
                group by s.id having s.reserved != count(*) filter (where a.status in ('booked','clarify'))
            ) as mismatches
        """) == 0
    result(f"Сеансов {total}, пересечений и расхождений нет")


def test_analytics(app, result):
    """БД | Запросы экспорта в тестовой схеме, контрольные суммы и состав полей | Числа согласованы, персональные поля исключены"""
    from analytics.export import queries
    headers = {
        "visits": "day specialist technique status payment bookings completed single_sales",
        "workload": "day specialist available_minutes worked_minutes",
        "revenue": "day single_sales plan_sales total_sales",
    }
    with app.app_context():
        exports = {}
        for name, sql in queries.items():
            rows = db.session.execute(text(sql))
            assert list(rows.keys()) == headers[name].split()
            exports[name] = rows.all()
            assert exports[name] and "ароматическим маслам" not in str(exports[name])
        total, completed, singles = db.session.execute(text("""
            select count(*), count(*) filter (where status='completed'),
                   sum(price) filter (where status='completed' and subscription_id is null)
            from appointments
        """)).one()
        plans = db.session.scalar(text("select sum(price) from subscriptions"))
        visits = exports["visits"]
        assert sum(row.bookings for row in visits) == total
        assert sum(row.completed for row in visits) == completed
        assert sum(row.single_sales for row in visits) == singles
        assert sum(row.total_sales for row in exports["revenue"]) == singles + plans
        assert all(0 <= row.worked_minutes <= row.available_minutes for row in exports["workload"])
    result(f"Сеансов {total}, выполнено {completed}, сумма {singles+plans} ₽, поля трёх выгрузок проверены")
