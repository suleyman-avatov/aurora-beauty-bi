
-- Выручка во всех витринах должна совпасть с выручкой из events_clean (все значения в колонке revenue равны)
SELECT 'events_clean' AS source,
       ROUND(SUM(price_clean), 2) AS revenue
FROM events_clean
WHERE event_type = 'purchase' AND price_clean > 0
UNION ALL
SELECT 'mart_arppu_monthly (по месяцам)', ROUND(SUM(revenue), 2)
FROM mart_arppu_monthly WHERE month <> 'ALL'
UNION ALL
SELECT 'mart_arppu_monthly (ALL)', ROUND(revenue, 2)
FROM mart_arppu_monthly WHERE month = 'ALL'
UNION ALL
SELECT 'mart_repeat_revenue (по месяцам)', ROUND(SUM(revenue_total), 2)
FROM mart_repeat_revenue WHERE month <> 'ALL'
UNION ALL
SELECT 'mart_repeat_revenue (первая + повторная, ALL)', ROUND(revenue_first_day + revenue_repeat, 2)
FROM mart_repeat_revenue WHERE month = 'ALL'
UNION ALL
SELECT 'mart_purchase_frequency', ROUND(SUM(revenue), 2)
FROM mart_purchase_frequency
UNION ALL
SELECT 'mart_arppu_dim (category_id)', ROUND(SUM(revenue), 2)
FROM mart_arppu_dim WHERE dim_type = 'category_id'
UNION ALL
SELECT 'mart_arppu_dim (brand)', ROUND(SUM(revenue), 2)
FROM mart_arppu_dim WHERE dim_type = 'brand';

--  Платящие и ARPPU за весь период: payers должен совпасть с 110 518 из проверок удержания (если данные те же)
SELECT month, active_users, payers, payer_share_pct, revenue, arppu
FROM mart_arppu_monthly
ORDER BY month;

-- Независимый расчёт выручки за 30 дней от первого события: должна совпасть со следующим запросом
WITH f AS (SELECT user_id, MIN(event_date) AS d0 FROM events_clean GROUP BY user_id),
m AS (SELECT MAX(event_date) AS max_dt FROM events_clean)
SELECT ROUND(SUM(e.price_clean), 2) AS revenue_d30
FROM events_clean e
JOIN f ON f.user_id = e.user_id
CROSS JOIN m
WHERE e.event_type = 'purchase' AND e.price_clean > 0
  AND f.d0 + 30 <= m.max_dt
  AND e.event_date >= f.d0 AND e.event_date <= f.d0 + 30;

--(пара). Та же цифра из витрины LTV
SELECT ROUND(SUM(revenue), 2) AS revenue_d30
FROM mart_ltv_visit
WHERE n_days = 30 AND is_complete;

-- LTV не убывает с ростом горизонта: ожидаем 0 нарушений
SELECT COUNT(*) AS violations
FROM (
  SELECT revenue,
         LAG(revenue) OVER (PARTITION BY cohort_date ORDER BY n_days) AS prev_revenue
  FROM mart_ltv_visit
  WHERE is_complete
)
WHERE prev_revenue IS NOT NULL AND revenue < prev_revenue;

-- Итоговый LTV по горизонтам (по полным когортам, отношение сумм): основа для выводов
SELECT n_days,
       SUM(cohort_size) AS users,
       ROUND(SUM(revenue), 0) AS revenue,
       ROUND(SUM(revenue) / SUM(cohort_size), 4) AS ltv,
       ROUND(100.0 * SUM(payers) / SUM(cohort_size), 2) AS payer_share_pct
FROM mart_ltv_visit
WHERE is_complete
GROUP BY n_days
ORDER BY n_days;

-- Вклад повторных покупок: по месяцам и за весь период
SELECT month, revenue_total, revenue_first_day, revenue_repeat, repeat_share_pct, payers, repeat_payers
FROM mart_repeat_revenue
ORDER BY month;

-- Распределение платящих по числу дней с покупками
SELECT purchase_days_group, payers, payers_share_pct, revenue, revenue_share_pct, revenue_per_payer
FROM mart_purchase_frequency
ORDER BY sort_order;

-- Топ-10 категорий и брендов по выручке (с долей «н/д» в брендах)
SELECT dim_type, dim_value, buyers, revenue, arppu, revenue_share_pct
FROM (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY dim_type ORDER BY revenue DESC) AS rn
  FROM mart_arppu_dim
)
WHERE rn <= 10
ORDER BY dim_type, rn;