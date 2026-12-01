CREATE OR REPLACE TABLE events_clean AS
SELECT event_time, CAST(event_time AS DATE) AS event_date,
        event_type, product_id, user_id, user_session, price,
        CASE 
            WHEN price > 0 THEN price 
         END AS price_clean,
         ANY_VALUE(category_id) AS category_id,
         ANY_VALUE(category_code) AS category_code,
         ANY_VALUE(brand) AS brand
FROM events_raw
GROUP BY event_time, event_type, product_id, user_id, user_session, price;

--Контроль объёма
SELECT (SELECT COUNT(*) FROM events_raw) AS rows_raw,
        COUNT(*) AS rows_clean,
        (SELECT COUNT(*) FROM events_raw) - COUNT(*) AS removed
FROM events_clean;

--Эффект дедупликации на покупки
SELECT 'raw' AS layer, COUNT(*), ROUND(SUM(price_clean), 0)
FROM events_raw WHERE event_type = 'purchase' AND price > 0
UNION ALL
SELECT 'clean', COUNT(*), ROUND(SUM(price_clean), 0)
FROM events_clean WHERE event_type = 'purchase' AND price_clean > 0;

--Дубли по типам событий
SELECT r.event_type, r.n AS raw_rows,
        c.n AS clean_raws,
        r.n - c.n AS removed,
        ROUND(100.0 * (r.n - c.n) / r.n, 2) AS pct_removed
FROM (SELECT event_type, COUNT(*) AS n FROM events_raw GROUP BY 1) r
JOIN (SELECT event_type, COUNT(*) AS n FROM events_clean GROUP BY 1) c USING (event_type)
ORDER BY 1;
