import duckdb, glob, os

FILES = "data/*.csv"         
OUT = "out"
os.makedirs(OUT, exist_ok=True)
con = duckdb.connect()

con.execute(f"""
CREATE VIEW events AS
SELECT
  CAST(substr(event_time, 1, 19) AS TIMESTAMP) AS event_time,
  event_type,
  product_id,
  category_id,
  NULLIF(category_code, '') AS category_code,
  NULLIF(brand, '') AS brand,
  TRY_CAST(price AS DOUBLE) AS price,
  user_id,
  user_session
FROM read_csv('{FILES}', all_varchar=true, union_by_name=true)
""")

profile = con.execute("""
SELECT
  COUNT(*)                                        AS rows_total,
  MIN(event_time)                                 AS min_time,
  MAX(event_time)                                 AS max_time,
  COUNT(DISTINCT user_id)                         AS users,
  SUM((user_id IS NULL)::INT)                     AS null_user_id,
  SUM((event_time IS NULL)::INT)                  AS null_event_time,
  SUM((price IS NULL)::INT)                       AS null_price,
  ROUND(100.0 * AVG((brand IS NULL)::INT), 2)         AS pct_null_brand,
  ROUND(100.0 * AVG((category_code IS NULL)::INT), 2) AS pct_null_category_code
FROM events
""").df()
profile.to_csv(f"{OUT}/profile.csv", index=False)

con.execute("""
COPY (SELECT event_type, COUNT(*) AS n, ROUND(AVG(price),2) AS avg_price,
             MIN(price) AS min_price, MAX(price) AS max_price
      FROM events GROUP BY 1 ORDER BY 2 DESC)
TO 'out/event_types.csv' (HEADER)
""")

dups = con.execute("""
SELECT COUNT(*) AS duplicate_rows FROM (
  SELECT 1 FROM events
  GROUP BY event_time, user_id, product_id, event_type
  HAVING COUNT(*) > 1)
""").df()
dups.to_csv(f"{OUT}/duplicates.csv", index=False)

con.execute("""
COPY (
WITH d AS (
  SELECT DISTINCT CAST(event_time AS DATE) AS dt, user_id FROM events
),
days AS (SELECT DISTINCT dt FROM d)
SELECT
  days.dt,
  (SELECT COUNT(DISTINCT user_id) FROM d WHERE d.dt = days.dt) AS dau,
  (SELECT COUNT(DISTINCT user_id) FROM d
     WHERE d.dt BETWEEN days.dt - 6  AND days.dt) AS wau,
  (SELECT COUNT(DISTINCT user_id) FROM d
     WHERE d.dt BETWEEN days.dt - 29 AND days.dt) AS mau
FROM days ORDER BY days.dt
) TO 'out/dau_wau_mau.csv' (HEADER)
""")

con.execute("""
COPY (
  SELECT * FROM events
  WHERE hash(user_id) % 400 = 0
  LIMIT 200000
) TO 'out/sample_users.csv' (HEADER)
""")
print("Готово, смотри папку out/")