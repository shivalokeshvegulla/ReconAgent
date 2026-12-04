"""Build a demo pipeline with real git history and a scheduler run log, to test root-cause correlation.

Usage: make_demo_pipeline.py <folder>   (e.g. demo)

Creates:
  <folder>/pipeline/      a git repo whose commits change the load logic over November 2026
  <folder>/run_log.jsonl  the scheduler's execution history (which commit ran, when, how)
  <folder>/demo.duckdb    demo_src (the source) and demo_tgt (the target as the pipeline left it)

The answer key is printed, not saved, so an agent reading the folder cannot see it.
"""
import json, os, pathlib, shutil, subprocess, sys
import duckdb

root = pathlib.Path(sys.argv[1])
repo = root / "pipeline"
shutil.rmtree(repo, ignore_errors=True)
repo.mkdir(parents=True)
(root / "demo.duckdb").unlink(missing_ok=True)


def git(*args, date=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Data Engineering", "GIT_AUTHOR_EMAIL": "data-eng@example.com",
           "GIT_COMMITTER_NAME": "Data Engineering", "GIT_COMMITTER_EMAIL": "data-eng@example.com"}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    return subprocess.run(["git", "-C", str(repo), *args], env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(files, message, date):
    for name, text in files.items():
        (repo / name).write_text(text)
    git("add", "-A")
    git("commit", "-q", "-m", message, date=date)
    return git("rev-parse", "--short", "HEAD")


HEADER = "-- Daily load: POS transactions into the reporting table demo_tgt\n"
V1 = HEADER + """CREATE OR REPLACE TABLE demo_tgt AS
SELECT txn_id, txn_date, type, amount, store_id
FROM demo_src;
"""
V3 = HEADER + """CREATE OR REPLACE TABLE demo_tgt AS
SELECT txn_id, txn_date, type, amount, store_id
FROM demo_src
WHERE amount >= 1;  -- drop zero-value test transactions
"""
V4 = HEADER + """CREATE OR REPLACE TABLE demo_tgt AS
SELECT txn_id, txn_date, type,
       CASE WHEN type = 'CARD' THEN amount * 100 ELSE amount END AS amount,  -- settlement wants minor units
       store_id
FROM demo_src
WHERE amount >= 1;  -- drop zero-value test transactions
"""
README = "# POS daily load\n\nLoads demo_src into demo_tgt once a day at 02:00 UTC.\n"

git("init", "-q")
c1 = commit({"pipeline.sql": V1, "README.md": README}, "Initial daily POS load", "2026-11-01T09:00:00Z")
c2 = commit({"README.md": README + "\nOwner: data engineering. Alerts go to #data-alerts.\n"},
            "Document owner and alert channel", "2026-11-10T11:30:00Z")
c3 = commit({"pipeline.sql": V3}, "Exclude zero-value test transactions", "2026-11-18T15:10:00Z")
c4 = commit({"pipeline.sql": V4}, "Send card amounts to settlement in minor units", "2026-11-25T10:45:00Z")
c5 = commit({"README.md": README.replace("POS daily load", "POS daily load (reporting)")
             + "\nOwner: data engineering. Alerts go to #data-alerts.\n"},
            "Rename job in README", "2026-11-28T16:20:00Z")

db = duckdb.connect(str(root / "demo.duckdb"))
db.execute("""CREATE TABLE demo_src AS
    SELECT i AS txn_id,
           DATE '2026-11-01' + CAST(i % 28 AS INTEGER) AS txn_date,
           ['CARD', 'CASH', 'TRANSFER', 'WALLET'][1 + i % 4] AS type,
           CAST((hash(i) % 100000) / 100.0 AS DECIMAL(12,2)) AS amount,
           'S' || lpad(CAST(i % 50 AS VARCHAR), 3, '0') AS store_id
    FROM range(1, 20001) t(i)""")
# The last full refresh ran commit c4; then a manual retry appended 2026-11-26 a second time.
db.execute(V4)
db.execute("""INSERT INTO demo_tgt
    SELECT txn_id, txn_date, type, CASE WHEN type = 'CARD' THEN amount * 100 ELSE amount END, store_id
    FROM demo_src WHERE amount >= 1 AND txn_date = DATE '2026-11-26'""")
n = lambda q: db.execute(q).fetchone()[0]
full_v1, full_v3 = n("SELECT COUNT(*) FROM demo_src"), n("SELECT COUNT(*) FROM demo_src WHERE amount >= 1")
appended = n("SELECT COUNT(*) FROM demo_src WHERE amount >= 1 AND txn_date = DATE '2026-11-26'")

runs = [
    ("2026-11-02T02:00:00Z", c1, "full_refresh", full_v1, "SUCCESS", "schedule"),
    ("2026-11-11T02:00:00Z", c2, "full_refresh", full_v1, "SUCCESS", "schedule"),
    ("2026-11-19T02:00:00Z", c3, "full_refresh", full_v3, "SUCCESS", "schedule"),
    ("2026-11-26T02:00:00Z", c4, "full_refresh", full_v3, "SUCCESS", "schedule"),
    ("2026-11-27T09:12:00Z", c4, "append", appended, "SUCCESS", "manual retry of 2026-11-26 after timeout alert"),
]
with open(root / "run_log.jsonl", "w") as f:
    for i, (started, sha, mode, rows, status, trigger) in enumerate(runs, 101):
        f.write(json.dumps({"run_id": i, "started": started, "commit": sha, "mode": mode,
                            "partition": "2026-11-26" if mode == "append" else "all",
                            "rows_written": rows, "status": status, "triggered_by": trigger}) + "\n")

print(f"Built {root}/pipeline (commits {c1} {c2} {c3} {c4} {c5}), {root}/run_log.jsonl, {root}/demo.duckdb")
print("ANSWER KEY (do not give to the agent):")
print(f"  missing_in_target {full_v1 - full_v3}: rows with amount < 1, filter added in {c3}")
print(f"  amount decimal_shift: CARD amounts x100, CASE added in {c4}")
print(f"  target duplicate_keys {appended}: run 105 appended partition 2026-11-26 again (execution history)")
print(f"  decoys: {c2} and {c5} touch only README; {c5} was never deployed (no run after it)")
