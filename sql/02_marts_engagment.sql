CREATE OR REPLACE TABLE mart_dau_wau_mau AS
WITH ud AS (
  SELECT DISTINCT event_date AS dt, user_id FROM events_clean
),
days AS (
  SELECT DISTINCT dt FROM ud
)
SELECT
  d.dt,
  COUNT(DISTINCT CASE WHEN u.dt = d.dt     THEN u.user_id END) AS dau,
  COUNT(DISTINCT CASE WHEN u.dt >= d.dt - 6 THEN u.user_id END) AS wau,
  COUNT(DISTINCT u.user_id)                                    AS mau,
  d.dt >= (SELECT MIN(dt) FROM days) + 29                      AS is_full_window
FROM days d
JOIN ud u ON u.dt BETWEEN d.dt - 29 AND d.dt
GROUP BY d.dt
ORDER BY d.dt;

-- Контроль: 123 дня, период 2019-10-01 .. 2020-01-31
SELECT COUNT(*) AS n_days, MIN(dt) AS min_dt, MAX(dt) AS max_dt,
       SUM((NOT is_full_window)::INT) AS warmup_days
FROM mart_dau_wau_mau;

-- Коэффициент липкости по всем дням и только по дням с полным 30-дневным окном
SELECT 'all days'  AS scope,
       ROUND(AVG(dau)) AS avg_dau, ROUND(AVG(mau)) AS avg_mau,
       ROUND(100.0 * AVG(dau) / AVG(mau), 2) AS sticky_pct
FROM mart_dau_wau_mau
UNION ALL
SELECT 'full window only',
       ROUND(AVG(dau)), ROUND(AVG(mau)),
       ROUND(100.0 * AVG(dau) / AVG(mau), 2)
FROM mart_dau_wau_mau
WHERE is_full_window;

-- Коэффициент липкости по месяцам (только дни с полным окном)
SELECT strftime(dt, '%Y-%m') AS month,
       ROUND(AVG(dau)) AS avg_dau,
       ROUND(AVG(wau)) AS avg_wau,
       ROUND(AVG(mau)) AS avg_mau,
       ROUND(100.0 * AVG(dau) / AVG(mau), 2) AS sticky_pct
FROM mart_dau_wau_mau
WHERE is_full_window
GROUP BY 1
ORDER BY 1;

SELECT COUNT(*) AS mismatches
FROM mart_dau_wau_mau m
JOIN read_csv('out/dau_wau_mau.csv') c ON m.dt = c.dt
WHERE m.dau <> c.dau OR m.wau <> c.wau OR m.mau <> c.mau;