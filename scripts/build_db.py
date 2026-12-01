import argparse
import sys
from pathlib import Path

import duckdb
ROOT = Path(__file__).resolve().parent.parent

p = argparse.ArgumentParser(description="Загрузка CSV в таблицу events_raw (DuckDB)")
p.add_argument("--csv-dir", default=str(ROOT / "data"), help="папка с CSV (по умолчанию <проект>/data)")
p.add_argument("--db", default=str(ROOT / "aurora.duckdb"), help="файл базы (по умолчанию <проект>/aurora.duckdb)")
args = p.parse_args()

csv_dir = Path(args.csv_dir).expanduser().resolve()
files = sorted(csv_dir.glob('*.csv'))

if not files:
    sys.exit(f"CSV не найдены в папке: {csv_dir}\nУкажи папку явно: python scripts/build_db.py --csv-dir ПУТЬ")

print(f"Папка с данными: {csv_dir}")
for f in files:
    print(f" {f.name} {f.stat().st_size / 1e6:.0f} МБ")

file_list = ", ".join("'" + f.as_posix().replace("'", "''") + "'" for f in files)

db_path = Path(args.db).expanduser().resolve()
print(f"База: {db_path}")
con = duckdb.connect(str(db_path))

try:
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
    FROM read_csv([{file_list}], all_varchar=true, union_by_name=true)
    """)
    n = con.execute("SELECT COUNT(*) FROM events_raw").fetchone()[0]
    print(f"rows: {n}")
finally:
    con.close() 