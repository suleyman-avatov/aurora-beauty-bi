SELECT event_type,
       SUM((price < 0)::INT) AS neg_rows,
       SUM((price = 0)::INT) AS zero_rows,
       ROUND(SUM(CASE WHEN price < 0 THEN price END), 2) AS neg_sum
FROM events_raw
GROUP BY 1
ORDER BY 1;

SELECT COALESCE(SUM(c - 1), 0) AS excess_rows, COUNT(*) AS dup_groups
FROM (
  SELECT COUNT(*) AS c
  FROM events_raw
  GROUP BY event_time, user_id, product_id, event_type, user_session, price
  HAVING COUNT(*) > 1
);

SELECT strftime(event_time, '%Y-%m') AS month,
       COUNT(*) AS n_rows,
       COUNT(DISTINCT user_id) AS users,
       COUNT(DISTINCT CASE WHEN event_type = 'purchase' THEN user_id END) AS buyers,
       ROUND(SUM(CASE WHEN event_type = 'purchase' AND price > 0 THEN price END), 0) AS revenue
FROM events_raw
GROUP BY 1
ORDER BY 1;