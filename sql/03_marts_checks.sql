-- К0. Размер витрины: по 4 строки (горизонта) на каждую когорту
SELECT cohort_type,
       COUNT(*) AS n_rows,
       COUNT(DISTINCT cohort_date) AS n_cohorts,
       MIN(cohort_date) AS first_cohort,
       MAX(cohort_date) AS last_cohort
FROM mart_retention
GROUP BY cohort_type
ORDER BY cohort_type;

-- К1. Все пользователи попали в когорты: числа в двух столбцах должны совпасть в обеих строках
SELECT 'visit' AS cohort_type,
       (SELECT SUM(cohort_size) FROM mart_retention WHERE cohort_type = 'visit' AND n_days = 1) AS in_cohorts,
       (SELECT COUNT(DISTINCT user_id) FROM events_clean) AS in_source
UNION ALL
SELECT 'purchase',
       (SELECT SUM(cohort_size) FROM mart_retention WHERE cohort_type = 'purchase' AND n_days = 1),
       (SELECT COUNT(DISTINCT user_id) FROM events_clean WHERE event_type = 'purchase' AND price_clean > 0);

-- К2. Итоговое удержание по горизонтам
SELECT cohort_type, n_days,
       SUM(cohort_size) AS users,
       SUM(retained_on_day) AS retained_on_day,
       ROUND(100.0 * SUM(retained_on_day) / SUM(cohort_size), 2) AS retention_pct,
       ROUND(100.0 * SUM(retained_within) / SUM(cohort_size), 2) AS retention_within_pct
FROM mart_retention
WHERE is_complete
GROUP BY cohort_type, n_days
ORDER BY cohort_type, n_days;

-- К3. Независимый расчёт D7
WITH f AS (SELECT user_id, MIN(event_date) AS d0 FROM events_clean GROUP BY user_id),
m AS (SELECT MAX(event_date) AS max_dt FROM events_clean)
SELECT COUNT(*) AS cohort_users,
       SUM((EXISTS (SELECT 1 FROM events_clean e
                    WHERE e.user_id = f.user_id AND e.event_date = f.d0 + 7))::INT) AS retained_d7
FROM f, m
WHERE f.d0 + 7 <= m.max_dt;

-- К3 (пара). Те же две цифры из витрины
SELECT SUM(cohort_size) AS cohort_users, SUM(retained_on_day) AS retained_d7
FROM mart_retention
WHERE cohort_type = 'visit' AND n_days = 7 AND is_complete;

-- К4. Логические проверки витрины
SELECT COUNT(*) AS violations
FROM mart_retention
WHERE is_complete AND (retained_within < retained_on_day OR retained_within > cohort_size);

-- К5. Итоговый отчёт по коэффициентам удержания (ключевые точки D1, D7, D14, D30)
SELECT cohort_type,
       n_days,
       SUM(cohort_size)                AS cohort_users,
       SUM(retained_on_day)            AS retained_users,
       ROUND(100.0 * SUM(retained_on_day)    / SUM(cohort_size), 2) AS retention_d_pct,
       ROUND(100.0 * SUM(retained_within)    / SUM(cohort_size), 2) AS retention_cumulative_pct
FROM mart_retention
WHERE is_complete
  AND n_days IN (1, 7, 14, 30)
GROUP BY cohort_type, n_days
ORDER BY cohort_type, n_days;

-- К6. Средний коэффициент удержания по всем когортам (итоговый KPI)
SELECT cohort_type,
       ROUND(100.0 * SUM(retained_on_day) / SUM(cohort_size), 2) AS avg_retention_d_pct,
       ROUND(100.0 * SUM(retained_within) / SUM(cohort_size), 2) AS avg_retention_cumulative_pct
FROM mart_retention
WHERE is_complete AND n_days = 30
GROUP BY cohort_type
ORDER BY cohort_type;
