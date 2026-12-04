-- Run this yourself in the Databricks SQL editor. The agent never creates tables.
-- Free Edition's default catalog is `workspace`. If yours is different, replace it everywhere.

CREATE SCHEMA IF NOT EXISTS workspace.recon_poc;
CREATE VOLUME IF NOT EXISTS workspace.recon_poc.raw;

-- Upload pos_transactions.csv and processor_transactions.csv to the volume, then:

CREATE OR REPLACE TABLE workspace.recon_poc.pos_src AS
SELECT * FROM read_files('/Volumes/workspace/recon_poc/raw/pos_transactions.csv',
                         format => 'csv', header => true);

CREATE OR REPLACE TABLE workspace.recon_poc.proc_raw AS
SELECT * FROM read_files('/Volumes/workspace/recon_poc/raw/processor_transactions.csv',
                         format => 'csv', header => true);

-- Map the processor columns to the POS names. `status` is left out on purpose:
-- APPROVED becoming SETTLED is a business rule, not an error.
CREATE OR REPLACE VIEW workspace.recon_poc.proc_tgt AS
SELECT reference_id AS transaction_id, card_id, amount, transaction_type,
       processed_at AS `timestamp`, merchant_id AS store_id,
       terminal_id, batch_id, authorization_code
FROM workspace.recon_poc.proc_raw;

-- Check the load itself: expect 25500 and 23750.
SELECT 'pos_src' AS t, COUNT(*) FROM workspace.recon_poc.pos_src
UNION ALL
SELECT 'proc_raw', COUNT(*) FROM workspace.recon_poc.proc_raw;
