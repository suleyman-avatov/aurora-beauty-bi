-- Покупки: одна строка на позицию покупки
CREATE OR REPLACE TEMP TABLE purchases AS
SELECT user_id, event_date AS dt, price_clean AS amount, category_id, brand
FROM events_clean
WHERE event_type = 'purchase' AND price_clean > 0;

-- Первая покупка пользователя
CREATE OR REPLACE TEMP TABLE first_purchase AS
SELECT user_id, MIN(dt) AS p0
FROM purchases
GROUP BY user_id;

-- Когорта визита: дата первого события пользователя
CREATE OR REPLACE TEMP TABLE visit_cohort AS
SELECT user_id, MIN(event_date) AS d0
FROM events_clean
GROUP BY user_id;

-- ARPPU и доля платящих по месяцам и за весь период
CREATE OR REPLACE TABLE mart_arppu_monthly AS
WITH act AS (
  SELECT strftime(event_date, '%Y-%m') AS month, COUNT(DISTINCT user_id) AS active_users
  FROM events_clean
  GROUP BY 1
),
pay AS (
  SELECT strftime(dt, '%Y-%m') AS month, COUNT(DISTINCT user_id) AS payers, SUM(amount) AS revenue
  FROM purchases
  GROUP BY 1
),
monthly AS (
  SELECT a.month, a.active_users, COALESCE(p.payers, 0) AS payers, COALESCE(p.revenue, 0) AS revenue
  FROM act a
  LEFT JOIN pay p USING (month)
),
total AS (
  SELECT 'ALL' AS month,
         (SELECT COUNT(DISTINCT user_id) FROM events_clean) AS active_users,
         (SELECT COUNT(DISTINCT user_id) FROM purchases)    AS payers,
         (SELECT SUM(amount) FROM purchases)                AS revenue
)
SELECT month, active_users, payers, revenue,
       ROUND(100.0 * payers / active_users, 2) AS payer_share_pct,
       ROUND(revenue / NULLIF(payers, 0), 2)   AS arppu
FROM (SELECT * FROM monthly UNION ALL SELECT * FROM total)
ORDER BY month;

-- LTV когорты визита: выручка пользователей когорты за дни D0 ... D0 + n (день D0 включён)
CREATE OR REPLACE TABLE mart_ltv_visit AS
WITH h(n) AS (VALUES (7), (14), (30)),
bounds AS (SELECT MAX(event_date) AS max_dt FROM events_clean),
sizes AS (
  SELECT d0 AS cohort_date, COUNT(*) AS cohort_size
  FROM visit_cohort
  GROUP BY d0
),
rev AS (
  SELECT c.d0 AS cohort_date, h.n,
         SUM(p.amount) AS revenue,
         COUNT(DISTINCT p.user_id) AS payers
  FROM visit_cohort c
  JOIN purchases p ON p.user_id = c.user_id AND p.dt >= c.d0 AND p.dt <= c.d0 + 30
  CROSS JOIN h
  WHERE p.dt <= c.d0 + h.n
  GROUP BY c.d0, h.n
)
SELECT
  s.cohort_date,
  h.n AS n_days,
  s.cohort_size,
  (s.cohort_date + h.n <= b.max_dt) AS is_complete,
  CASE WHEN s.cohort_date + h.n <= b.max_dt THEN COALESCE(r.revenue, 0) END AS revenue,
  CASE WHEN s.cohort_date + h.n <= b.max_dt THEN COALESCE(r.payers, 0) END  AS payers,
  CASE WHEN s.cohort_date + h.n <= b.max_dt
       THEN ROUND(COALESCE(r.revenue, 0) / s.cohort_size, 4) END AS ltv,
  CASE WHEN s.cohort_date + h.n <= b.max_dt
       THEN ROUND(100.0 * COALESCE(r.payers, 0) / s.cohort_size, 2) END AS payer_share_pct
FROM sizes s
CROSS JOIN h
CROSS JOIN bounds b
LEFT JOIN rev r ON r.cohort_date = s.cohort_date AND r.n = h.n
ORDER BY s.cohort_date, h.n;

--  Вклад повторных покупок в выручку по месяцам и за весь период
CREATE OR REPLACE TABLE mart_repeat_revenue AS
WITH pp AS (
  SELECT p.user_id, p.dt, p.amount, f.p0, strftime(p.dt, '%Y-%m') AS month
  FROM purchases p
  JOIN first_purchase f USING (user_id)
)
SELECT month,
       SUM(amount) AS revenue_total,
       COALESCE(SUM(CASE WHEN dt = p0 THEN amount END), 0) AS revenue_first_day,
       COALESCE(SUM(CASE WHEN dt > p0 THEN amount END), 0) AS revenue_repeat,
       ROUND(100.0 * COALESCE(SUM(CASE WHEN dt > p0 THEN amount END), 0) / SUM(amount), 2) AS repeat_share_pct,
       COUNT(DISTINCT user_id) AS payers,
       COUNT(DISTINCT CASE WHEN dt > p0 THEN user_id END) AS repeat_payers
FROM pp
GROUP BY month
UNION ALL
SELECT 'ALL',
       SUM(amount),
       COALESCE(SUM(CASE WHEN dt = p0 THEN amount END), 0),
       COALESCE(SUM(CASE WHEN dt > p0 THEN amount END), 0),
       ROUND(100.0 * COALESCE(SUM(CASE WHEN dt > p0 THEN amount END), 0) / SUM(amount), 2),
       COUNT(DISTINCT user_id),
       COUNT(DISTINCT CASE WHEN dt > p0 THEN user_id END)
FROM pp
ORDER BY month;

-- Распределение платящих по числу дней с покупками
CREATE OR REPLACE TABLE mart_purchase_frequency AS
WITH u AS (
  SELECT user_id, COUNT(DISTINCT dt) AS purchase_days, SUM(amount) AS revenue
  FROM purchases
  GROUP BY user_id
),
b AS (
  SELECT CASE WHEN purchase_days >= 5 THEN 5 ELSE purchase_days END AS sort_order,
         CASE WHEN purchase_days >= 5 THEN '5+' ELSE CAST(purchase_days AS VARCHAR) END AS purchase_days_group,
         user_id, revenue
  FROM u
)
SELECT sort_order, purchase_days_group,
       COUNT(*) AS payers,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS payers_share_pct,
       ROUND(SUM(revenue), 2) AS revenue,
       ROUND(100.0 * SUM(revenue) / SUM(SUM(revenue)) OVER (), 2) AS revenue_share_pct,
       ROUND(SUM(revenue) / COUNT(*), 2) AS revenue_per_payer
FROM b
GROUP BY sort_order, purchase_days_group
ORDER BY sort_order;

-- ARPPU по category_id и brand (покупатели одной категории пересекаются с другими, поэтому суммы buyers не складываются)
CREATE OR REPLACE TABLE mart_arppu_dim AS
SELECT 'category_id' AS dim_type,
       CAST(category_id AS VARCHAR) AS dim_value,
       COUNT(*) AS purchase_rows,
       COUNT(DISTINCT user_id) AS buyers,
       SUM(amount) AS revenue,
       ROUND(SUM(amount) / COUNT(DISTINCT user_id), 2) AS arppu,
       ROUND(100.0 * SUM(amount) / (SELECT SUM(amount) FROM purchases), 2) AS revenue_share_pct
FROM purchases
GROUP BY category_id
UNION ALL
SELECT 'brand',
       COALESCE(brand, 'н/д'),
       COUNT(*),
       COUNT(DISTINCT user_id),
       SUM(amount),
       ROUND(SUM(amount) / COUNT(DISTINCT user_id), 2),
       ROUND(100.0 * SUM(amount) / (SELECT SUM(amount) FROM purchases), 2)
FROM purchases
GROUP BY COALESCE(brand, 'н/д')
ORDER BY dim_type, revenue DESC;