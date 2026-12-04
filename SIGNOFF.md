# Phase 4 sign-off: reconciliation agent POC

Status on 2026-12-04. Six items from the build guide's "Done means" list.

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Offline tests pass | ✅ Done | `.venv/bin/pytest -q`: 5 passed (includes the read-only guard test) |
| 2 | Counts match your manual SQL on one pilot table | ✅ Done | All 7 queries in section A matched `recon.py` (2026-12-04) |
| 3 | Planted defects in a dev copy are found and categorised | ✅ Done | PaySim: all 7 defects found, 100 rows each (`reports/paysim_tgt_2026-12-04.md`) |
| 4 | Causes in the report carry evidence, or say Unknown | ✅ Done, you review | Both reports label every cause Confirmed / Likely / Unknown with its evidence |
| 5 | The Databricks identity cannot write | ✅ Done | Service principal `recon-agent-readonly`; `scripts/probe_write.py` printed `PASS: read-only` (2026-12-04) |
| 6 | Security has approved what is sent to the model | ⏳ Security | Section C |

## A. Manual check on the pilot table (run in the Databricks SQL editor)

| Query | Expected (from `recon.py`) |
|---|---|
| `SELECT COUNT(*) FROM workspace.recon_poc.pos_src` | 25,500 |
| `SELECT COUNT(*) FROM workspace.recon_poc.proc_tgt` | 23,750 |
| `SELECT COUNT(*) FROM workspace.recon_poc.pos_src s LEFT ANTI JOIN workspace.recon_poc.proc_tgt t USING (transaction_id)` | 1,729 |
| `SELECT COUNT(*) FROM (SELECT transaction_id FROM workspace.recon_poc.pos_src GROUP BY 1 HAVING COUNT(*) > 1)` | 259 |
| `SELECT COUNT(*) FROM (SELECT transaction_id FROM workspace.recon_poc.proc_tgt GROUP BY 1 HAVING COUNT(*) > 1)` | 238 |
| `SELECT SUM(amount) FROM workspace.recon_poc.pos_src` | 304,696.16 |
| `SELECT SUM(amount) FROM workspace.recon_poc.proc_tgt` | 308,041.749 |

## B. Read-only login

Two layers protect the data:

1. **The login (the real protection).** A service principal that only has `SELECT` on `workspace.recon_poc`.
2. **The OAuth scope.** The service principal's secret only carries `sql:read:restricted-query`, and `recon.py` asks for that scope only. Tested: reconciliation and Delta history give identical results under this login.
3. **The code (a third layer).** `recon.py` refuses any statement that does not start with SELECT, WITH or DESCRIBE, or that contains `;`. That includes a hostile `filter:` in a config. Tested in `test_only_read_queries_are_sent`.

`scripts/probe_write.py` tries a write on purpose to prove item 5. It is blocked for the agent in `.claude/settings.json`; only you run it.

## C. What reaches the model (for security review)

The model is Claude, used through Claude Code. The same workflow can also run in Google Antigravity. There the same data goes to Google's model instead, so security approval is needed for each tool used. Antigravity's command permissions live in its own settings, not in this repo (see README step 5).

**Sent to the model**
- From `recon.py`:
  - table names and the config's `filter`;
  - column names and types;
  - row, distinct and null counts per column;
  - **sums of number columns** (business totals, e.g. the amount totals);
  - counts of mismatches per category.
- From `git log -p -n 15` on `code_path`: the full code diffs of the pipeline repo. Anything committed there, including any hard-coded secret, reaches the model.
- From `history.py`:
  - Delta history: operation, operation parameters, job and workspace IDs, write metrics.
  - User IDs and names are dropped.
  - Operation parameters can contain literal values, e.g. a `DELETE` or `MERGE` predicate.
- Databricks error messages, if a query fails. These can quote query text, and sometimes a value that failed to cast.
- The config, CLAUDE.md, the skill, and anything you type in the chat.

**Not sent to the model**
- Row values from the tables. `recon.py` returns aggregates only.
- Credentials. `.env` is read by `recon.py` itself; Claude is denied `Read(./.env)`.
- Files in `data/`. Claude is denied `Read(./data/**)`.
  - Note: before this rule was added, Claude printed the PaySim CSV header and 2 sample rows during Phase 2. PaySim is public synthetic data.

**Limits of these controls** (as the build guide says): the settings file reduces accidents but does not sandbox Claude. A Bash command can still reach files and variables. The read-only login is what actually protects the data.

**Questions for security**
- Are aggregate totals (sums) acceptable to send?
- Is sending pipeline code diffs acceptable?
- Which Claude plan and data-retention terms apply?
