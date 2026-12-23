"""Выгрузка только сгруппированных показателей, без полей анкеты и клиентов."""
import os
from pathlib import Path
import psycopg2
from dotenv import dotenv_values

OUT = Path(__file__).parent
config = dotenv_values(os.environ.get("STUDIO_ENV", Path(os.environ["LOCALAPPDATA"]) / "MassageStudioBT51/.env"))
queries = {
    "visits": """
    SELECT a.starts_at::date AS day, 'Мастер ' || s.employee_id AS specialist,
           t.name AS technique, CASE a.status WHEN 'completed' THEN 'Завершено'
           WHEN 'cancelled' THEN 'Отменено' WHEN 'booked' THEN 'Запланировано'
           ELSE 'Уточнить' END AS status,
           CASE WHEN a.subscription_id IS NULL THEN 'Разово' ELSE 'Абонемент' END AS payment,
           count(*) AS bookings, count(*) FILTER (WHERE a.status='completed') AS completed,
           sum(CASE WHEN a.status='completed' AND a.subscription_id IS NULL THEN a.price ELSE 0 END) AS single_sales
    FROM appointments a JOIN shifts s ON s.id=a.shift_id JOIN techniques t ON t.id=a.technique_id
    GROUP BY 1,2,3,4,5 ORDER BY 1,2,3,4,5""",
    "workload": """
    WITH per_shift AS (
      SELECT s.id, s.starts_at::date AS day, 'Мастер ' || s.employee_id AS specialist,
             extract(epoch FROM s.ends_at-s.starts_at)/60 AS available,
             coalesce(sum(extract(epoch FROM a.ends_at-a.starts_at)/60)
                      FILTER (WHERE a.status='completed'),0) AS worked
      FROM shifts s LEFT JOIN appointments a ON s.id=a.shift_id
      WHERE s.ends_at < timezone('Europe/Moscow',now()) GROUP BY s.id
    ) SELECT day,specialist,sum(available)::int AS available_minutes,
      sum(worked)::int AS worked_minutes FROM per_shift GROUP BY 1,2 ORDER BY 1,2""",
    "revenue": """
    SELECT day, sum(single_sales) AS single_sales, sum(plan_sales) AS plan_sales,
           sum(single_sales+plan_sales) AS total_sales FROM (
      SELECT starts_at::date AS day, price AS single_sales, 0 AS plan_sales
      FROM appointments WHERE status='completed' AND subscription_id IS NULL
      UNION ALL SELECT purchased_at::date, 0, price FROM subscriptions
    ) x GROUP BY day ORDER BY day"""
}
if __name__ == '__main__':
    with psycopg2.connect(config["DATABASE_URL"].replace("+psycopg2", "")) as connection:
        connection.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with connection.cursor() as cur:
            for name, query in queries.items():
                with (OUT / (name + ".csv")).open("wb") as file:
                    cur.copy_expert(f"COPY ({query}) TO STDOUT WITH (FORMAT CSV, HEADER, ENCODING 'UTF8')", file)
                print(name, cur.rowcount)
    
