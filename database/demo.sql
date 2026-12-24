-- Выделите один запрос и нажмите Ctrl+Enter.
-- 1. Последние регистрации. После создания профиля повторите запрос.
SELECT id, username AS "Логин", role AS "Роль", active AS "Активен"
FROM demo.users ORDER BY id DESC LIMIT 20;

-- 2. Связи между записью, клиентом, сменой, мастером и услугой.
SELECT a.id, a.starts_at AS "Начало", u.username AS "Клиент",
       e.name AS "Мастер", t.name AS "Услуга", a.price AS "Цена", a.status AS "Статус"
FROM public.appointments a
JOIN demo.users u ON u.id = a.client_id
JOIN public.shifts s ON s.id = a.shift_id
JOIN public.employees e ON e.id = s.employee_id
JOIN public.techniques t ON t.id = a.technique_id
ORDER BY a.id DESC LIMIT 25;

-- 3. Сколько записей приходится на каждую услугу.
SELECT t.name AS "Услуга", count(a.id) AS "Записи"
FROM public.techniques t LEFT JOIN public.appointments a ON a.technique_id = t.id
GROUP BY t.id, t.name ORDER BY count(a.id) DESC;
