---
name: reconcile
description: Reconcile a source table with its Databricks target and report likely causes. Takes a config file path, optionally followed by --duckdb <file> for offline mode.
---
Config: $ARGUMENTS

1. Run: .venv/bin/python scripts/recon.py $ARGUMENTS
2. If it errors, show the error and stop. Never invent numbers.
3. If status is PASS, say so in one line and stop.
4. If status is FAIL, investigate before writing anything:
   - Read the config for code_path, then run: git -C <code_path> log -p -n 15
   - Unless --duckdb was given, run: .venv/bin/python scripts/history.py <history_table from the config, else the target table>
     (Delta history only exists for tables, not views. In --duckdb mode there is no history: say so.)
   - Match each finding to a cause:
     missing_in_target: a filter, an inner join, late data, a partial load
     duplicate_keys: a rerun that appends, or a MERGE key that is not unique
     decimal_shift: a units or scale bug, such as cents stored as rupees
     rounding: DECIMAL scale, or rounding applied at a different step
     same_day_different_time: processing lag, usually not a defect
     different, on a date column: time zone or format
     missing_value or case_or_spaces: cleansing rules, empty string versus NULL
     schema type_changes: a data type changed during migration
5. Write reports/<table>_<date>.md with the verdict, the counts side by side,
   mismatches per column, each cause marked Confirmed, Likely or Unknown with its
   evidence, recommendations, and one SQL query that would prove each cause.
   Always state keys_skipped_as_duplicate: those rows had no value check.
6. Reply with the verdict, the top three findings and the report path.

Say Unknown when you have no evidence. A commit near the failure date is not proof.
