-- phase: contract
-- Compensating rollback for 0003_durable_collections. Run only to
-- undo the expand before real data depends on it, on a branch
-- first. Rows in the four tables are lost; export first if any row
-- matters. After launch this file is history, fixes go forward.
BEGIN;

DROP TABLE IF EXISTS support_threads;
DROP TABLE IF EXISTS challenge_entries;
DROP TABLE IF EXISTS code_hub_entries;
DROP TABLE IF EXISTS lifecycle_alerts;

COMMIT;
