"""Run this YOURSELF (not the agent) to prove the login in .env cannot write.

It tries to create a one-row table in two schemas. Both should be refused.
If one succeeds, the table is dropped again and the login is NOT read-only.
"""
import sys
from recon import databricks_runner

catalog = sys.argv[1] if len(sys.argv) > 1 else "workspace"
run = databricks_runner(guard=lambda q: q)  # the read-only guard is lifted on purpose here
ok = True
for schema in ("recon_poc", "default"):
    table = f"{catalog}.{schema}.zz_write_probe"
    try:
        run(f"CREATE TABLE {table} AS SELECT 1 AS x")
    except Exception as e:
        print(f"DENIED   {table}  ({type(e).__name__})")
        continue
    ok = False
    print(f"ALLOWED  {table}  <- this login can write; dropping the probe table")
    run(f"DROP TABLE {table}")
print("PASS: read-only" if ok else "FAIL: the login can write")
