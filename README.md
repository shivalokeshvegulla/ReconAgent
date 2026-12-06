# Recon Agent

An AI agent that reconciles a source table with a target table in Databricks:
- counts rows, distinct values, nulls and duplicate keys;
- finds missing and extra keys;
- puts column mismatches into categories;
- investigates causes from Git and Delta history;
- writes a report.

**Python measures, the AI explains.** All database access is read-only.

Works in **Claude Code** and in **Google Antigravity**. The same scripts and the same `/reconcile` workflow run in both.

| | Claude Code | Antigravity |
|---|---|---|
| Rules | `CLAUDE.md` (imports `AGENTS.md`) | `AGENTS.md` |
| `/reconcile` workflow | `.claude/skills/reconcile/SKILL.md` | `.agents/skills/reconcile/SKILL.md` (identical copy) |
| Command permissions | `.claude/settings.json` (in repo) | Antigravity settings (per device, see step 5) |

## Commands

| Info | Command |
|---|---|
| Full agent on Databricks | `/reconcile config/giftcard_dbx.yaml` |
| Full agent offline | `/reconcile config/paysim.yaml --duckdb data/paysim.duckdb` |
| Just the numbers, no AI | `.venv/bin/python scripts/recon.py config/giftcard_dbx.yaml` |
| Tests | `.venv/bin/pytest -q` |

## Set up on a new device

You need Python 3.9 or newer, Git, and Claude Code or Antigravity.

**1. Clone**
```bash
git clone https://github.com/shivalokeshvegulla/ReconAgent.git
cd ReconAgent
```

**2. Create the Python environment**

macOS or Linux:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q
```

Windows (PowerShell):
```powershell
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pytest -q
```

Expect `7 passed`. On Windows, also change `.venv/bin/python` to `.venv\Scripts\python` in both `SKILL.md` files.

**3. Credentials (never committed)**

Copy `.env.example` to `.env` and fill it in. Do not paste these values into any AI chat.
```
DATABRICKS_HOST=dbc-xxxx.cloud.databricks.com
DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/xxxx
DATABRICKS_CLIENT_ID=<service principal client id>
DATABRICKS_CLIENT_SECRET=<OAuth secret, scope sql:read:restricted-query>
```
- Use the read-only service principal `recon-agent-readonly`.
- Don't add `DATABRICKS_TOKEN` as well: the agent should use only the read-only login.
- Then check that the login can't write. Run this yourself; the agent must not run it:
  ```bash
  .venv/bin/python scripts/probe_write.py
  ```
  Expect `PASS: read-only`.

**4. Check the connection without AI**
```bash
.venv/bin/python scripts/recon.py config/giftcard_dbx.yaml
```
Expect `"missing_in_target": 1729` and `"status": "FAIL"`. The gift card data has known defects.

**5. Open it in your AI tool**

*Claude Code:* open the folder and run `/reconcile config/giftcard_dbx.yaml`.

*Antigravity:*
1. **File → Open Folder** → the `ReconAgent` folder. Antigravity loads `AGENTS.md` and the skill from `.agents/skills/` automatically.
2. Check that both loaded: **…** menu in the agent panel → **Customizations**.
3. Set the permission preset to **Request Review**: **Settings → General → Global Permissions**. The agent then asks before every command.
4. Add these permission rules. In the CLI they go in `~/.gemini/antigravity-cli/settings.json`; in the IDE, add the same entries under Settings → Permissions.
   ```json
   {
     "permissions": {
       "allow": [
         "command(.venv/bin/python scripts/recon.py)",
         "command(.venv/bin/python scripts/history.py)",
         "command(.venv/bin/python scripts/make_doc.py)",
         "command(.venv/bin/pytest)",
         "command(git log)",
         "command(git -C)"
       ],
       "deny": [
         "read_file(.env)",
         "read_file(data)",
         "command(.venv/bin/python scripts/probe_write.py)",
         "command(cat .env)"
       ]
     }
   }
   ```
5. In the agent panel, run `/reconcile config/giftcard_dbx.yaml`.
6. The scripts need network access to reach Databricks. Antigravity's default terminal sandbox has no network, so when the agent asks to run `recon.py` outside the sandbox, approve it.

**Offline mode (no Databricks).** Download PaySim from https://www.kaggle.com/datasets/ealaxi/paysim1 into `data/`, then run:
```bash
.venv/bin/python scripts/make_test_data.py data/PS_20174392719_1491204439457_log.csv data/paysim.duckdb
```
Then run `/reconcile config/paysim.yaml --duckdb data/paysim.duckdb`.

**Root-cause test (no Databricks, no download).** This builds a small pipeline with real git commits and a scheduler run log, with known bugs planted in it:
```bash
.venv/bin/python scripts/make_demo_pipeline.py demo
```
- The answer key is printed to your terminal only. Don't paste it to the agent.
- Then run `/reconcile config/demo_pipeline.yaml --duckdb demo/demo.duckdb`.
- The agent should name the commit or run behind each mismatch and prove it with filter checks.

## Where the output goes

- **Word report:** `reports/<table>_<date>.docx`. Each run produces one. It contains:
  1. a plain-English summary for managers, with key numbers and a PASS/FAIL verdict;
  2. what was compared;
  3. counts side by side;
  4. schema differences;
  5. mismatches per column, with what each category means;
  6. findings, with causes labelled Confirmed, Likely or Unknown;
  7. recommendations;
  8. the investigation evidence;
  9. the SQL that would prove each cause.
- **The files behind it**, also in `reports/`:
  - `<table>_<date>.json`: the raw numbers from `recon.py`. Every number in the document comes from here.
  - `<table>_<date>_findings.json`: the agent's explanations.
  - To rebuild the document without AI: `.venv/bin/python scripts/make_doc.py <config> <result.json> <findings.json> <out.docx>`.
- Reports stay on the device that ran them and are not in Git, because they describe your data.
- **The AI's reply:** the verdict, the top 3 findings and the report path.
- **Audit trail:** Databricks → SQL Warehouses → **Query History**, filtered by the service principal. It shows every query the agent ran.

## Guardrails

See `SIGNOFF.md`. In short:
1. The read-only service principal.
2. The read-only OAuth scope.
3. A query guard in `recon.py` that blocks anything except SELECT, WITH and DESCRIBE.
4. Tool permissions in each AI tool.
5. Only aggregates are sent to the AI model, never row values.

**Switching AI tools changes who receives that data.** Claude Code sends it to Anthropic; Antigravity sends it to Google (Gemini, or whichever model you pick). Security approval applies to each one.
