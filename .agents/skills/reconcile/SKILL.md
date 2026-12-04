---
name: reconcile
description: Reconcile a source table with its Databricks target, investigate causes and write a Word summary report. Takes a config file path, optionally followed by --duckdb <file> for offline mode.
---
Config: $ARGUMENTS

Run every command from the project root (the folder that holds AGENTS.md); cd there first.

Name every output of this run reports/<name>_<YYYY-MM-DD>, where <name> is the last part of
the target table name (e.g. proc_tgt).

1. Run: .venv/bin/python scripts/recon.py $ARGUMENTS --out reports/<name>_<date>.json
2. If it errors, show the error and stop. Never invent numbers.
3. If status is PASS, skip step 4. Write findings with a one-paragraph summary only, then go to step 6.
4. If status is FAIL, investigate before writing anything:
   - Read the config for code_path, then run: git -C <code_path> log -p -n 15
   - Unless --duckdb was given, run: .venv/bin/python scripts/history.py <history_table from the config, else the target table>
     (Delta history only exists for tables, not views. In --duckdb mode there is no Delta history: say so.)
   - If the config has run_log, read that file: the scheduler's execution history (when each run
     happened, which commit it deployed, full refresh or append, rows written, who triggered it).
   - Build a timeline: each commit and each run in date order. A commit only matters if a run
     deployed it before the target was last written. A commit that never ran cannot be the cause.
   - Match each finding to a cause:
     missing_in_target: a filter, an inner join, late data, a partial load
     duplicate_keys: a rerun that appends, or a MERGE key that is not unique
     decimal_shift: a units or scale bug, such as cents stored as rupees
     rounding: DECIMAL scale, or rounding applied at a different step
     same_day_different_time: processing lag, usually not a defect
     different, on a date column: time zone or format
     missing_value or case_or_spaces: cleansing rules, empty string versus NULL
     schema type_changes: a data type changed during migration
   - Test each suspected cause with numbers, not by reading alone. Copy the config to
     reports/<name>_<date>_check<N>.yaml, add a filter: that isolates the suspect rows (for example
     amount < 1, type = 'CARD', txn_date = '2026-11-26'), and run recon.py on it with the same
     --duckdb argument if any. Then run the opposite filter. If the problem is fully inside the filter
     and absent outside it, the numbers support the cause.
     Each check re-runs every query, so keep to about 10 checks: filter on low-cardinality columns
     (type, date, status) and test the most likely causes first.
   - Label a cause Confirmed only when a specific commit or run explains it AND a filter check shows
     the problem is exactly the rows that change touches. Name the commit hash or run id in the evidence.
     A diff that fits without a filter check is Likely. Nothing that fits is Unknown.
5. Write reports/<name>_<date>_findings.json with exactly these keys:
   {
     "mode": "Databricks" or "Offline (DuckDB)",
     "config": "<config path>",
     "summary": ["2-4 short plain-English paragraphs for a manager: what was compared, the verdict,
                  what matters most, business impact, what happens next. No jargon."],
     "findings": [{"finding": "...", "cause": "...", "label": "Confirmed|Likely|Unknown",
                   "evidence": "...", "proof_sql": "one SQL query a person can run to prove it"}],
     "recommendations": ["...ordered by importance"],
     "evidence": ["the timeline of commits and runs, what history.py and the run log showed, each filter check and its result"]
   }
   Order findings by importance. Always mention keys_skipped_as_duplicate: those rows had no value check.
   Every number you write must come from recon.py output in this run (step 1 or a filter check).
6. Run: .venv/bin/python scripts/make_doc.py <config> reports/<name>_<date>.json reports/<name>_<date>_findings.json reports/<name>_<date>.docx
7. Reply with the verdict, the top three findings and the path of the .docx.

Say Unknown when you have no evidence. A commit near the failure date is not proof.
