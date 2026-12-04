Info                  	Command
Full agent on Databricks	/reconcile config/giftcard_dbx.yaml
Full agent offline	/reconcile config/paysim.yaml --duckdb data/paysim.duckdb
Just the numbers, no AI	.venv/bin/python scripts/recon.py config/giftcard_dbx.yaml
Tests	.venv/bin/pytest -q
