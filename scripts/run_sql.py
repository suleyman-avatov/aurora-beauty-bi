import sys, time, argparse
import duckdb
from pathlib import Path

p = argparse.ArgumentParser(description='Запуск SQL-файла в DuckDB')
p.add_argument("sql_file", help="путь к .sql файлу")
p.add_argument("--db", default="aurora.duckdb", help="файл базы DuckDB")
p.add_argument("--rows", type=int, default=30, help="макс. строк в выводе SELECT")
args = p.parse_args()

sql = Path(args.sql_file).read_text(encoding='UTF-8')
con = duckdb.connect(args.db)

try:
    statements = con.extract_statements(sql)
    for i, stmt in enumerate(statements, 1):
        t0 = time.time()
        try:
            res = con.execute(stmt)
        except Exception as e:
            print(f"ОШИБКА в statement #{i}\n {stmt.query.strip()[:500]}\n\n{e}")
            sys.exit(1)

        if stmt.type == duckdb.StatementType.SELECT:
            df = res.fetchdf()
            print(f"--- #{i}: {len(df)} строк, {time.time()-t0:.1f} c")
            print(df.head(args.rows).to_string(index=False))
            if len(df) > args.rows:
                print(f"... показано {args.rows} из {len(df)}")
            print() 
        else:
            print(f"--- #{i}: ok, {time.time()-t0:.1f} c")
finally:
    con.close()