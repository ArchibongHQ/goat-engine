-- phase: contract
-- Compensating rollback for 0001_schema_v1. This is the last step of
-- a full teardown, never the first: run the 0004 compensating script,
-- then the 0003 compensating script, then the 0002 compensating
-- script before this one, in that order, so no later object still
-- references the 0001 tables. Branch first,
-- Peter approval before any live Neon write, branch or main.
-- rollback note: drops every 0001 table and both enum types. All
-- rows are lost; export first if any row matters. Extensions
-- (pgcrypto, vector) stay installed on purpose: dropping an
-- extension can cascade into objects this script does not own.
-- After launch this file is history, fixes go forward.
BEGIN;

DROP TABLE IF EXISTS bundle_embeddings;
DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS bundles;
DROP TABLE IF EXISTS subscriptions;
DROP TABLE IF EXISTS users;

DROP TYPE IF EXISTS subscription_status;
DROP TYPE IF EXISTS tier;

COMMIT;
