
import argparse
import csv
import glob
import sys
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent

NUMERIC_PREFIXES = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UTINYINT", "USMALLINT",
                    "UINTEGER", "UBIGINT", "UHUGEINT", "FLOAT", "REAL", "DOUBLE", "DECIMAL")
STEPS = ("numeric", "top", "dups", "time", "activity", "sample")

EPILOG = r"""
Примеры:
  # любые данные: схема, пропуски, статистика, частые значения, дубли, выборка
  python scripts/get_data.py data

  # лог событий: добавить охват по времени, помесячную динамику, DAU/WAU/MAU
  python scripts/get_data.py data --time-col event_time --user-col user_id `
      --event-col event_type --value-col price --value-event purchase

  # один Parquet-файл, дубли только по ключу заказа
  python scripts/get_data.py orders.parquet --dup-key order_id,line_no

  # CSV с разделителем ';' и «сложными» типами, только частые значения и дубли
  python scripts/get_data.py "D:\dump\*.csv" --delimiter ";" --all-varchar --steps top,dups
"""


def q(name):
    return '"' + str(name).replace('"', '""') + '"'


def lit(value):
    return "'" + str(value).replace("'", "''") + "'"


def find_files(source):
    p = Path(source).expanduser()
    if any(ch in source for ch in "*?["):
        return sorted(Path(x) for x in glob.glob(str(p)))
    if p.is_dir():
        found = []
        for pattern in ("*.csv", "*.csv.gz", "*.tsv", "*.parquet"):
            found += list(p.glob(pattern))
        return sorted(found)
    if p.is_file():
        return [p]
    return []


def main():
    ap = argparse.ArgumentParser(description="Универсальное профилирование данных (DuckDB)",
                                 epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", nargs="?", default=str(ROOT / "data"),
                    help="файл, папка или маска (*.csv); по умолчанию <проект>/data")
    ap.add_argument("--out-dir", default=str(ROOT / "out"), help="папка результатов (по умолчанию <проект>/out)")
    ap.add_argument("--name", help="имя подпапки результатов (по умолчанию имя папки источника)")
    ap.add_argument("--steps", default="all",
                    help="какие блоки считать через запятую: " + ",".join(STEPS) + " (по умолчанию all)")
    ap.add_argument("--time-col", help="столбец со временем события")
    ap.add_argument("--user-col", help="столбец с идентификатором пользователя")
    ap.add_argument("--event-col", help="столбец с типом события")
    ap.add_argument("--value-col", help="числовой столбец(ы) со значением, например price (через запятую)")
    ap.add_argument("--value-event", help="тип события, по которому суммировать --value-col (например purchase)")
    ap.add_argument("--dup-key", help="столбцы-ключ дубликатов через запятую (по умолчанию все столбцы)")
    ap.add_argument("--wau-days", type=int, default=7, help="окно WAU в днях (по умолчанию 7)")
    ap.add_argument("--mau-days", type=int, default=30, help="окно MAU в днях (по умолчанию 30)")
    ap.add_argument("--max-categories", type=int, default=50,
                    help="столбцы с таким числом разных значений или меньше считаются категориальными")
    ap.add_argument("--top-n", type=int, default=10, help="сколько частых значений выводить")
    ap.add_argument("--sample-pct", type=float, default=0.25,
                    help="доля выборки в процентах, 0 отключает (по умолчанию 0.25)")
    ap.add_argument("--sample-key", help="столбец, по которому брать выборку целиком (по умолчанию --user-col)")
    ap.add_argument("--delimiter", help="разделитель CSV, например ';' или '\\t' (по умолчанию определяется)")
    ap.add_argument("--all-varchar", action="store_true",
                    help="читать все столбцы как текст (если автоопределение типов падает)")
    ap.add_argument("--materialize", action="store_true",
                    help="загрузить данные в память один раз (быстрее на повторных блоках, нужна RAM)")
    args = ap.parse_args()

    files = find_files(args.source)
    if not files:
        sys.exit(f"Файлы не найдены: {args.source}\nУкажи файл, папку или маску: python scripts/get_data.py ПУТЬ")
    kinds = {"parquet" if f.suffix.lower() == ".parquet" else "csv" for f in files}
    if len(kinds) > 1:
        sys.exit("В источнике смешаны Parquet и CSV, укажи один тип файлов (папку или маску).")
    fmt = kinds.pop()

    out = Path(args.out_dir).expanduser().resolve() / (args.name or files[0].resolve().parent.name or "dataset")
    out.mkdir(parents=True, exist_ok=True)

    print(f"Источник: {args.source}  ({len(files)} файл(ов), формат {fmt})")
    for f in files[:20]:
        print(f"  {f.name}  {f.stat().st_size / 1e6:.0f} МБ")
    if len(files) > 20:
        print(f"  ... и ещё {len(files) - 20}")
    print(f"Результаты: {out}\n")

    file_list = ", ".join(lit(Path(f).resolve().as_posix()) for f in files)
    if fmt == "parquet":
        reader = f"read_parquet([{file_list}], union_by_name=true)"
    else:
        opts = ["union_by_name=true"]
        if args.all_varchar:
            opts.append("all_varchar=true")
        if args.delimiter:
            delim = "\t" if args.delimiter in ("\\t", "tab") else args.delimiter
            opts.append(f"delim={lit(delim)}")
        reader = f"read_csv([{file_list}], {', '.join(opts)})"

    con = duckdb.connect()
    con.execute(f"CREATE {'TABLE' if args.materialize else 'VIEW'} src AS SELECT * FROM {reader}")

    cols = [(r[0], r[1]) for r in con.execute("DESCRIBE src").fetchall()]
    colmap = {c.lower(): c for c, _ in cols}

    def resolve(name):
        key = name.strip().lower()
        if key not in colmap:
            sys.exit(f"Столбец '{name}' не найден. Доступные столбцы: {', '.join(c for c, _ in cols)}")
        return colmap[key]

    time_col = resolve(args.time_col) if args.time_col else None
    user_col = resolve(args.user_col) if args.user_col else None
    event_col = resolve(args.event_col) if args.event_col else None
    value_cols = [resolve(x) for x in args.value_col.split(",") if x.strip()] if args.value_col else []
    dup_cols = [resolve(x) for x in args.dup_key.split(",") if x.strip()] if args.dup_key else []

    wanted = set(STEPS) if args.steps.strip().lower() == "all" else {s.strip().lower() for s in args.steps.split(",")}
    wanted.discard("schema")  # схема считается всегда
    unknown = wanted - set(STEPS)
    if unknown:
        sys.exit(f"Неизвестные блоки: {', '.join(sorted(unknown))}. Допустимо: {', '.join(STEPS)}")

    if time_col:
        con.execute(f"""
        CREATE VIEW ev AS
        SELECT *, CAST(__ts AS DATE) AS __dt FROM (
          SELECT *, TRY_CAST(substr(CAST({q(time_col)} AS VARCHAR), 1, 19) AS TIMESTAMP) AS __ts FROM src)
        """)

    def save(filename, sql):
        path = lit((out / filename).as_posix())
        con.execute(f"COPY ({sql}) TO {path} (HEADER, DELIMITER ',')")
        print(f"  сохранено: {filename}")

    def write_rows(filename, header, rows):
        with open(out / filename, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)
        print(f"  сохранено: {filename}")

    failed = []

    def run(step, fn):
        t0 = time.time()
        print(f"[{step}]")
        try:
            fn()
        except Exception as e:  
            failed.append(step)
            print(f"  ОШИБКА в блоке '{step}': {e}")
        print(f"  {time.time() - t0:.1f} c\n")

    distinct = {}

    def step_schema():
        parts = []
        for i, (c, t) in enumerate(cols):
            parts += [f"COUNT({q(c)}) AS nn{i}", f"approx_count_distinct({q(c)}) AS d{i}"]
            if not (t.startswith(("STRUCT", "MAP", "UNION")) or t.endswith("]")):
                parts += [f"CAST(MIN({q(c)}) AS VARCHAR) AS mn{i}", f"CAST(MAX({q(c)}) AS VARCHAR) AS mx{i}"]
        res = con.execute(f"SELECT COUNT(*) AS n, {', '.join(parts)} FROM src")
        names = [d[0] for d in res.description]
        rec = dict(zip(names, res.fetchone()))
        n = rec["n"]
        rows = []
        for i, (c, t) in enumerate(cols):
            nn = rec[f"nn{i}"]
            distinct[c] = rec[f"d{i}"]
            pct = round(100.0 * (n - nn) / n, 2) if n else None
            rows.append([c, t, n, n - nn, pct, rec[f"d{i}"], rec.get(f"mn{i}"), rec.get(f"mx{i}")])
        write_rows("schema.csv", ["column_name", "data_type", "n_rows", "n_nulls", "pct_null",
                                  "approx_distinct", "min_value", "max_value"], rows)
        print(f"  строк: {n:,}".replace(",", " ") + f", столбцов: {len(cols)}")
        for r in rows:
            if r[4]:
                print(f"  пропуски: {r[0]} = {r[4]}%")

    run("schema", step_schema)

    def step_numeric():
        exprs = []
        for c, t in cols:
            if t.upper().startswith(NUMERIC_PREFIXES):
                exprs.append((c, q(c)))
            elif c in value_cols:
                exprs.append((c, f"TRY_CAST({q(c)} AS DOUBLE)"))
        if not exprs:
            print("  числовых столбцов нет (для текстовых укажи --value-col)")
            return
        parts = []
        for i, (c, e) in enumerate(exprs):
            parts += [f"COUNT({e}) AS n{i}", f"AVG({e}) AS avg{i}", f"STDDEV_SAMP({e}) AS sd{i}",
                      f"MIN({e}) AS mn{i}", f"quantile_cont({e}, 0.25) AS q1_{i}",
                      f"quantile_cont({e}, 0.5) AS med{i}", f"quantile_cont({e}, 0.75) AS q3_{i}",
                      f"MAX({e}) AS mx{i}", f"SUM(({e} < 0)::INT) AS neg{i}", f"SUM(({e} = 0)::INT) AS zero{i}"]
        res = con.execute(f"SELECT {', '.join(parts)} FROM src")
        names = [d[0] for d in res.description]
        rec = dict(zip(names, res.fetchone()))

        def f4(x):
            return None if x is None else round(float(x), 4)
        rows = [[c, rec[f"n{i}"], f4(rec[f"avg{i}"]), f4(rec[f"sd{i}"]), f4(rec[f"mn{i}"]), f4(rec[f"q1_{i}"]),
                 f4(rec[f"med{i}"]), f4(rec[f"q3_{i}"]), f4(rec[f"mx{i}"]), rec[f"neg{i}"] or 0, rec[f"zero{i}"] or 0]
                for i, (c, _) in enumerate(exprs)]
        write_rows("numeric_stats.csv", ["column_name", "n_values", "mean", "std", "min", "q25", "median",
                                         "q75", "max", "n_negative", "n_zero"], rows)
        if event_col and value_cols:
            branches = []
            for v in value_cols:
                e = f"TRY_CAST({q(v)} AS DOUBLE)"
                branches.append(
                    f"SELECT {q(event_col)} AS event, {lit(v)} AS column_name, COUNT(*) AS n_rows, "
                    f"ROUND(AVG({e}), 2) AS avg_value, MIN({e}) AS min_value, MAX({e}) AS max_value, "
                    f"SUM(({e} < 0)::INT) AS n_negative, SUM(({e} = 0)::INT) AS n_zero "
                    f"FROM src GROUP BY 1")
            save("numeric_by_event.csv", " UNION ALL ".join(branches) + " ORDER BY 2, 3 DESC")

    if "numeric" in wanted:
        run("numeric", step_numeric)

    def step_top():
        total = con.execute("SELECT COUNT(*) FROM src").fetchone()[0]
        rows = []
        for c, _ in cols:
            d = distinct.get(c) or 0
            if not (0 < d <= args.max_categories or c == event_col):
                continue
            res = con.execute(f"SELECT {q(c)} AS v, COUNT(*) AS n FROM src GROUP BY 1 "
                              f"ORDER BY n DESC, 1 LIMIT {int(args.top_n)}").fetchall()
            for v, n in res:
                rows.append([c, "" if v is None else v, n, round(100.0 * n / total, 2) if total else None])
        if not rows:
            print(f"  категориальных столбцов (до {args.max_categories} значений) нет")
            return
        write_rows("top_values.csv", ["column_name", "value", "n", "pct_of_rows"], rows)

    if "top" in wanted:
        run("top", step_top)

    def step_dups():
        keys = dup_cols or [c for c, _ in cols]
        kl = ", ".join(q(k) for k in keys)
        total, excess, groups = con.execute(f"""
            SELECT (SELECT COUNT(*) FROM src), COALESCE(SUM(c - 1), 0), COUNT(*)
            FROM (SELECT COUNT(*) AS c FROM src GROUP BY {kl} HAVING COUNT(*) > 1)""").fetchone()
        excess = int(excess)
        write_rows("duplicates.csv",
                   ["total_rows", "excess_rows", "dup_groups", "pct_excess", "rows_after_dedup", "key_columns"],
                   [[total, excess, groups, round(100.0 * excess / total, 4) if total else None,
                     total - excess, ", ".join(dup_cols) if dup_cols else "ALL"]])
        print(f"  лишних строк: {excess:,} ({100.0 * excess / total:.2f}%)".replace(",", " ") if total else "")
        if event_col:
            gk = keys + ([event_col] if event_col not in keys else [])
            gl = ", ".join(q(k) for k in gk)
            totals = dict(con.execute(f"SELECT {q(event_col)}, COUNT(*) FROM src GROUP BY 1").fetchall())
            res = con.execute(f"""
                SELECT ev, SUM(c - 1) AS excess_rows, COUNT(*) AS dup_groups
                FROM (SELECT {q(event_col)} AS ev, COUNT(*) AS c FROM src GROUP BY {gl} HAVING COUNT(*) > 1)
                GROUP BY 1 ORDER BY 2 DESC""").fetchall()
            write_rows("duplicates_by_event.csv", ["event", "excess_rows", "dup_groups", "pct_of_event_rows"],
                       [[e, int(x), g, round(100.0 * int(x) / totals[e], 2) if totals.get(e) else None]
                        for e, x, g in res])

    if "dups" in wanted:
        run("dups", step_dups)

    def step_time():
        n, parsed, tmin, tmax, dmin, dmax, ndays = con.execute(
            "SELECT COUNT(*), COUNT(__ts), MIN(__ts), MAX(__ts), MIN(__dt), MAX(__dt), COUNT(DISTINCT __dt) FROM ev"
        ).fetchone()
        if not parsed:
            print(f"  не удалось разобрать время в столбце {time_col} (ожидается формат ГГГГ-ММ-ДД чч:мм:сс)")
            return
        span = (dmax - dmin).days + 1
        write_rows("time_range.csv", ["time_col", "n_rows", "n_unparsed", "min_ts", "max_ts",
                                      "days_with_data", "days_in_range", "missing_days"],
                   [[time_col, n, n - parsed, tmin, tmax, ndays, span, span - ndays]])
        print(f"  период: {tmin} .. {tmax}, пропущенных дней: {span - ndays}")
        sel = ["strftime(__ts, '%Y-%m') AS month", "COUNT(*) AS n_rows"]
        if user_col:
            sel.append(f"COUNT(DISTINCT {q(user_col)}) AS n_users")
        for v in value_cols:
            e = f"TRY_CAST({q(v)} AS DOUBLE)"
            cond = f"{e} > 0"
            if event_col and args.value_event:
                cond += f" AND {q(event_col)} = {lit(args.value_event)}"
            sel.append(f"ROUND(SUM(CASE WHEN {cond} THEN {e} END), 2) AS {q('sum_' + v)}")
            if user_col and event_col and args.value_event:
                sel.append(f"COUNT(DISTINCT CASE WHEN {cond} THEN {q(user_col)} END) AS {q('payers_' + v)}")
        save("monthly.csv", f"SELECT {', '.join(sel)} FROM ev WHERE __ts IS NOT NULL GROUP BY 1 ORDER BY 1")

    if "time" in wanted:
        if time_col:
            run("time", step_time)
        else:
            print("[time] пропущено: нужен --time-col\n")

    # ---------- DAU / WAU / MAU ----------
    def step_activity():
        w, m = max(args.wau_days, 1), max(args.mau_days, 1)
        con.execute(f"""
        CREATE TEMP TABLE act AS
        WITH ud AS (
          SELECT DISTINCT __dt AS dt, {q(user_col)} AS uid FROM ev
          WHERE __dt IS NOT NULL AND {q(user_col)} IS NOT NULL),
        days AS (SELECT DISTINCT dt FROM ud)
        SELECT d.dt,
          COUNT(DISTINCT CASE WHEN u.dt = d.dt THEN u.uid END)             AS dau,
          COUNT(DISTINCT CASE WHEN u.dt >= d.dt - {w - 1} THEN u.uid END)  AS wau,
          COUNT(DISTINCT u.uid)                                            AS mau,
          d.dt >= (SELECT MIN(dt) FROM days) + {m - 1}                     AS is_full_window
        FROM days d JOIN ud u ON u.dt BETWEEN d.dt - {m - 1} AND d.dt
        GROUP BY d.dt ORDER BY d.dt""")
        save("dau_wau_mau.csv", "SELECT * FROM act ORDER BY dt")
        summary = """
          SELECT 'all days' AS scope, COUNT(*) AS n_days, ROUND(AVG(dau)) AS avg_dau, ROUND(AVG(mau)) AS avg_mau,
                 ROUND(100.0 * AVG(dau) / AVG(mau), 2) AS sticky_pct FROM act
          UNION ALL
          SELECT 'full window only', COUNT(*), ROUND(AVG(dau)), ROUND(AVG(mau)),
                 ROUND(100.0 * AVG(dau) / AVG(mau), 2) FROM act WHERE is_full_window"""
        save("activity_summary.csv", summary)
        for r in con.execute(summary).fetchall():
            print(f"  {r[0]}: дней {r[1]}, средний DAU {r[2]}, средний MAU {r[3]}, Sticky {r[4]}%")
        print(f"  окна: WAU = {w} дн., MAU = {m} дн.; первые {m - 1} дн. периода окно неполное (is_full_window = false)")

    if "activity" in wanted:
        if time_col and user_col:
            run("activity", step_activity)
        else:
            print("[activity] пропущено: нужны --time-col и --user-col\n")

    def step_sample():
        key = resolve(args.sample_key) if args.sample_key else user_col
        if key:
            thr = max(1, int(round(args.sample_pct * 100)))  # доля ключей из 10 000
            sql = f"SELECT * FROM src WHERE hash({q(key)}) % 10000 < {thr}"
            print(f"  выборка по ключу {key}: около {args.sample_pct}% значений, история каждого сохраняется")
        else:
            sql = f"SELECT * FROM (SELECT * FROM src USING SAMPLE {args.sample_pct} PERCENT (bernoulli))"
            print(f"  случайная выборка строк: {args.sample_pct}% (ключ не задан)")
        save("sample.csv", sql)

    if "sample" in wanted and args.sample_pct > 0:
        run("sample", step_sample)

    con.close()
    print("Готово." if not failed else f"Готово, но блоки с ошибками: {', '.join(failed)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()