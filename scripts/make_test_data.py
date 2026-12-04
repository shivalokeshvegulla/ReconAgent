"""Build a 'legacy' source and a 'migrated' target from PaySim, with known defects."""
import sys
import duckdb

csv_path, db_path = sys.argv[1], sys.argv[2]
db = duckdb.connect(db_path)
# PaySim has no unique id or date, so both are derived once, before the copy.
db.execute("""CREATE OR REPLACE TABLE paysim_src AS
    SELECT row_number() OVER () AS txn_id,
           CAST(DATE '2026-01-01' + CAST((step - 1) // 24 AS INTEGER) AS VARCHAR) AS txn_date,
           type, CAST(amount AS DECIMAL(18,2)) AS amount, nameDest, isFraud
    FROM (SELECT * FROM read_csv_auto(?) LIMIT 100000)""", [csv_path])
db.execute("""CREATE OR REPLACE TABLE paysim_tgt AS
    SELECT txn_id,
           CAST(txn_date AS DATE) + CASE WHEN txn_id % 1000 = 5 THEN 1 ELSE 0 END AS txn_date,
           CASE WHEN txn_id % 1000 = 6 THEN lower(type) ELSE type END AS type,
           CAST(amount AS DECIMAL(18,3))
             + CASE txn_id % 1000 WHEN 3 THEN 0.004 WHEN 4 THEN 5 ELSE 0 END AS amount,
           CASE WHEN txn_id % 1000 = 7 THEN NULL ELSE nameDest END AS nameDest,
           isFraud
    FROM paysim_src WHERE txn_id % 1000 <> 1""")
db.execute("INSERT INTO paysim_tgt SELECT * FROM paysim_tgt WHERE txn_id % 1000 = 2")
n = db.execute("SELECT COUNT(*) FROM paysim_src WHERE txn_id % 1000 = 1").fetchone()[0]
print(f"Planted about {n} rows per defect: missing, duplicated, rounding, wrong amount, "
      "date +1, lower-case type, null nameDest")
