import duckdb

CSV = "data/*.csv"      
DB  = "aurora.duckdb"

con = duckdb.connect(DB)
con.execute(f"""
CREATE OR REPLACE TABLE events_raw AS
SELECT
  CAST(substr(event_time, 1, 19) AS TIMESTAMP) AS event_time,
  event_type,
  CAST(product_id AS BIGINT)   AS product_id,
  CAST(category_id AS HUGEINT) AS category_id,
  NULLIF(category_code, '')    AS category_code,
  NULLIF(brand, '')            AS brand,
  TRY_CAST(price AS DOUBLE)    AS price,
  CAST(user_id AS BIGINT)      AS user_id,
  user_session
FROM read_csv('{CSV}', all_varchar=true, union_by_name=true)
""")
print("rows:", con.execute("SELECT COUNT(*) FROM events_raw").fetchone()[0])
con.close()