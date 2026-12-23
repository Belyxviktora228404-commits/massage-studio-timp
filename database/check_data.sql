-- Только чтение. В демонстрационной базе ожидаются ≥ 5000 сеансов и нули во всех проверках.
SELECT count(*) AS appointments_total FROM appointments;

WITH periods AS (
    SELECT a.starts_at,
           max(a.ends_at) OVER (PARTITION BY s.employee_id ORDER BY a.starts_at, a.id
               ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS staff_end,
           max(a.ends_at) OVER (PARTITION BY a.client_id ORDER BY a.starts_at, a.id
               ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS client_end
    FROM appointments a JOIN shifts s ON s.id = a.shift_id
    WHERE a.status <> 'cancelled'
)
SELECT count(*) FILTER (WHERE starts_at < staff_end) AS staff_conflicts,
       count(*) FILTER (WHERE starts_at < client_end) AS client_conflicts
FROM periods;

SELECT count(*) AS invalid_assignments
FROM appointments a JOIN shifts s ON s.id = a.shift_id
LEFT JOIN employee_techniques et ON et.employee_id = s.employee_id AND et.technique_id = a.technique_id
WHERE et.technique_id IS NULL OR a.starts_at < s.starts_at OR a.ends_at > s.ends_at;

SELECT count(*) AS invalid_balances FROM subscriptions s
WHERE s.reserved <> (SELECT count(*) FROM appointments a WHERE a.subscription_id = s.id
                    AND a.status IN ('booked', 'clarify'))
   OR s.remaining <> (SELECT coalesce(sum(e.delta), 0) FROM subscription_events e
                     WHERE e.subscription_id = s.id);