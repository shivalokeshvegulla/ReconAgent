"""Compare a source table with a target table. Read-only: returns counts, never row values."""
import datetime, json, os, re, sys
import yaml

NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,2}$")


def safe(name):
    if not NAME.match(name):
        raise ValueError(f"unsafe name: {name}")
    return name


READ = re.compile(r"^\s*(SELECT|WITH|DESCRIBE)\b", re.IGNORECASE)


def read_only(query):
    """Second line of defence after the read-only login: one read statement, nothing else."""
    if not READ.match(query) or ";" in query:
        raise ValueError(f"refusing non-read query: {query[:60]}")
    return query


def label(col, kind, tol):
    """SQL CASE that names the difference in one column of one row."""
    s, t = f"s.{col}", f"t.{col}"
    text_s, text_t = f"CAST({s} AS STRING)", f"CAST({t} AS STRING)"
    rules = [(f"{s} IS NOT DISTINCT FROM {t}", "match"),
             (f"{s} IS NULL OR {t} IS NULL", "missing_value")]
    if kind == "number":
        a, b = f"TRY_CAST({s} AS DECIMAL(38,6))", f"TRY_CAST({t} AS DECIMAL(38,6))"
        rules += [(f"{a} = {b}", "match"),
                  (f"ABS({a} - {b}) <= {float(tol)}", "rounding"),
                  (f"{a} = {b} * 10 OR {a} * 10 = {b} OR {a} = {b} * 100 OR {a} * 100 = {b}",
                   "decimal_shift")]
    if kind == "date":
        a, b = f"TRY_CAST({s} AS DATE)", f"TRY_CAST({t} AS DATE)"
        rules += [(f"{a} IS NULL OR {b} IS NULL", "unreadable_date"),
                  (f"{a} = {b}", "same_day_different_time")]
    rules += [(f"{text_s} = {text_t}", "match"),
              (f"LOWER(TRIM({text_s})) = LOWER(TRIM({text_t}))", "case_or_spaces")]
    whens = " ".join(f"WHEN {cond} THEN '{name}'" for cond, name in rules)
    return f"CASE {whens} ELSE 'different' END"


def column_types(run, table):
    found = {}
    for row in run(f"DESCRIBE {table}"):
        if not row[0] or row[0].startswith("#"):
            break  # Databricks lists partition details after the columns
        found[row[0].lower()] = str(row[1]).lower()
    return found


def reconcile(cfg, run_any):
    run = lambda q: run_any(read_only(q))
    src, tgt = safe(cfg["source"]), safe(cfg["target"])
    keys = [safe(k) for k in cfg["keys"]]
    cols = {safe(c): kind for c, kind in cfg["columns"].items()}
    where = cfg.get("filter") or "1=1"  # trusted: written by whoever owns the table
    tol = cfg.get("tolerance", 0.01)
    k = ", ".join(keys)
    out = {"source": src, "target": tgt, "filter": where,
           "run_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}

    a, b = column_types(run, src), column_types(run, tgt)
    out["schema"] = {"only_in_source": sorted(a.keys() - b.keys()),
                     "only_in_target": sorted(b.keys() - a.keys()),
                     "type_changes": {c: [a[c], b[c]]
                                      for c in sorted(a.keys() & b.keys()) if a[c] != b[c]}}
    absent = sorted(c for c in [*keys, *cols] if c.lower() not in a or c.lower() not in b)
    if absent:
        return {**out, "status": "FAIL", "reason": f"columns missing on one side: {absent}"}

    out["counts"] = {}
    for side, table in (("source", src), ("target", tgt)):
        rows = f"(SELECT * FROM {table} WHERE {where}) x"
        picks = ["COUNT(*)"]
        for c, kind in cols.items():
            picks += [f"COUNT(DISTINCT {c})",
                      f"SUM(CASE WHEN {c} IS NULL THEN 1 ELSE 0 END)",
                      f"SUM(TRY_CAST({c} AS DECIMAL(38,6)))" if kind == "number" else "NULL"]
        got = run(f"SELECT {', '.join(picks)} FROM {rows}")[0]
        side_out = {"rows": got[0], "columns": {}}
        for i, c in enumerate(cols):
            stat = {"distinct": got[1 + 3 * i], "nulls": got[2 + 3 * i] or 0}
            if got[3 + 3 * i] is not None:
                stat["sum"] = str(got[3 + 3 * i])
            side_out["columns"][c] = stat
        side_out["duplicate_keys"] = run(
            f"SELECT COUNT(*) FROM (SELECT {k} FROM {rows} GROUP BY {k} HAVING COUNT(*) > 1) d")[0][0]
        out["counts"][side] = side_out

    both = f"WITH s0 AS (SELECT * FROM {src} WHERE {where}), t0 AS (SELECT * FROM {tgt} WHERE {where})"
    same = lambda x, y: " AND ".join(f"{x}.{c} IS NOT DISTINCT FROM {y}.{c}" for c in keys)
    out["missing_in_target"] = run(
        f"{both} SELECT COUNT(*) FROM s0 s WHERE NOT EXISTS (SELECT 1 FROM t0 t WHERE {same('s','t')})")[0][0]
    out["extra_in_target"] = run(
        f"{both} SELECT COUNT(*) FROM t0 s WHERE NOT EXISTS (SELECT 1 FROM s0 t WHERE {same('s','t')})")[0][0]

    # Values are compared only where the key appears once on each side, so no join fans out.
    unique = (f", su AS (SELECT {k} FROM s0 GROUP BY {k} HAVING COUNT(*) = 1)"
              f", tu AS (SELECT {k} FROM t0 GROUP BY {k} HAVING COUNT(*) = 1)")
    pairs = (f"FROM s0 s JOIN su u ON {same('u','s')} JOIN t0 t ON {same('s','t')}"
             f" JOIN tu v ON {same('v','s')}")
    out["rows_compared"] = run(f"{both}{unique} SELECT COUNT(*) {pairs}")[0][0]
    out["keys_skipped_as_duplicate"] = run(
        f"{both} SELECT COUNT(*) FROM (SELECT {k} FROM s0 GROUP BY {k} HAVING COUNT(*) > 1"
        f" UNION SELECT {k} FROM t0 GROUP BY {k} HAVING COUNT(*) > 1) d")[0][0]

    out["mismatches"] = {}
    for c, kind in cols.items():
        counted = run(f"{both}{unique} SELECT kind, COUNT(*) FROM "
                      f"(SELECT {label(c, kind, tol)} AS kind {pairs}) m GROUP BY kind")
        found = {kind_name: n for kind_name, n in counted if kind_name != "match"}
        if found:
            out["mismatches"][c] = found

    out["status"] = "PASS" if (out["counts"]["source"] == out["counts"]["target"]
                               and not out["missing_in_target"] and not out["extra_in_target"]
                               and not out["mismatches"]) else "FAIL"
    return out


def load_env(path=os.path.join(os.path.dirname(__file__), "..", ".env")):
    """Read KEY=value lines from .env into the environment, so secrets never pass through chat."""
    if os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.strip().split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def databricks_runner(guard=read_only):
    from databricks import sql
    load_env()
    host = os.environ["DATABRICKS_HOST"]
    if os.environ.get("DATABRICKS_CLIENT_ID"):  # service principal (OAuth), the read-only login
        from databricks.sdk.core import Config, oauth_service_principal
        os.environ.pop("DATABRICKS_TOKEN", None)  # the SDK reads env too; never mix logins
        cfg = Config(host=f"https://{host}", client_id=os.environ["DATABRICKS_CLIENT_ID"],
                     client_secret=os.environ["DATABRICKS_CLIENT_SECRET"],
                     # read-only scope on the secret: a third layer after the grants and read_only()
                     scopes=os.environ.get("DATABRICKS_SCOPES", "sql:read:restricted-query"))
        auth = {"credentials_provider": lambda: oauth_service_principal(cfg)}
    else:  # personal access token
        auth = {"access_token": os.environ["DATABRICKS_TOKEN"]}
    conn = sql.connect(server_hostname=host, http_path=os.environ["DATABRICKS_HTTP_PATH"], **auth)

    def run(query):
        with conn.cursor() as cur:
            cur.execute(guard(query))
            return [tuple(r) for r in cur.fetchall()]
    return run


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        config = yaml.safe_load(f)
    if "--duckdb" in sys.argv:  # offline mode, for test data
        import duckdb
        db = duckdb.connect(sys.argv[sys.argv.index("--duckdb") + 1], read_only=True)
        runner = lambda q: db.execute(q).fetchall()
    else:
        runner = databricks_runner()
    text = json.dumps(reconcile(config, runner), indent=2, default=str)
    if "--out" in sys.argv:  # also save the result, for make_doc.py
        with open(sys.argv[sys.argv.index("--out") + 1], "w") as f:
            f.write(text)
    print(text)
