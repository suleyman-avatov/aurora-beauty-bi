CREATE OR REPLACE TEMP TABLE user_days AS 
SELECT 'visit' AS cohort_type, user_id, event_date AS dt
FROM (SELECT DISTINCT user_id, event_date FROM events_clean)
UNION ALL
SELECT 'purchase' AS cohort_type, user_id, event_date AS dt
FROM (SELECT DISTINCT user_id, event_date FROM events_clean
    WHERE event_type = 'purchase' AND price_clean > 0);

CREATE OR REPLACE TEMP TABLE cohorts AS
SELECT cohort_type, user_id, MIN(dt) AS d0
FROM user_days
GROUP BY cohort_type, user_id;

CREATE OR REPLACE TEMP TABLE offsets AS
SELECT c.cohort_type, c.d0, c.user_id, u.dt - c.d0 AS k
FROM cohorts c
JOIN user_days u ON u.cohort_type = c.cohort_type AND u.user_id = c.user_id
WHERE u.dt > c.d0 AND u.dt <= c.d0 + 30;

CREATE OR REPLACE TABLE mart_retention AS
WITH h(n) AS (VALUES (1), (7), (14), (30)),
bounds as (SELECT MAX(event_date) AS max_dt FROM events_clean),
sizes AS (
    SELECT cohort_type, d0 AS cohort_date, COUNT(*) AS cohort_size
    FROM cohorts
    GROUP BY cohort_type, d0
),
ret AS (
  SELECT o.cohort_type, o.d0 AS cohort_date, h.n,
         COUNT(DISTINCT CASE WHEN o.k = h.n THEN o.user_id END)  AS retained_on_day,
         COUNT(DISTINCT CASE WHEN o.k <= h.n THEN o.user_id END) AS retained_within
  FROM offsets o
  CROSS JOIN h
  GROUP BY o.cohort_type, o.d0, h.n
),

SELECT s.cohort_type, s.cohort_date, h.n AS n_days, s.cohort_size, (s.cohort_date + h.n <= b.max_dt) AS is_complete,
        CASE WHEN s.cohort_date + h.n <= b.max_dt THEN COALESCE(r.retained_on_day, 0) END AS retained_on_day,
        CASE WHEN s.cohort_date + h.n <= b.max_dt THEN COALESCE(r.retained_within, 0) END AS retained_within,
        CASE WHEN s.cohort_date + h.n <= b.max_dt THEN ROUND(100.0 * COALESCE(r.retained_on_day, 0) / s.cohort_size, 2) END AS retention_pct,
        CASE WHEN s.cohort_date + h.n <= b.max_dt THEN ROUND(100.0 * COALESCE(r.retained_within, 0) / s.cohort_size, 2) END AS retained_within_pct
FROM sizes s 
CROSS JOIN h
CROSS JOIN bounds b
LEFT JOIN ret r ON r.cohort_type = s.cohort_type AND r.cohort_date = s.cohort_date AND r.n = h.n
ORDER BY s.cohort_type, s.cohort_date, h.n;