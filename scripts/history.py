"""Print recent Delta history for a table (user names are left out)."""
import json, sys
from recon import databricks_runner, safe

rows = databricks_runner()(f"DESCRIBE HISTORY {safe(sys.argv[1])} LIMIT 20")
print(json.dumps([{"version": r[0], "time": r[1], "operation": r[4], "parameters": r[5],
                   "job": r[6], "metrics": r[-3]} for r in rows], indent=2, default=str))
# metrics is read from the end: newer runtimes add a column in the middle of the row.
