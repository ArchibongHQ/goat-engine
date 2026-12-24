-- Rollback for 0004. Export subscriber_records and the state version
-- first. Dropping these tables deletes the only Neon copy of identity,
-- trial, referral, entitlement, payment, support, chat and audit
-- records written through the subscriber storage seam.
BEGIN;
DROP TABLE IF EXISTS subscriber_records;
DROP TABLE IF EXISTS subscriber_state_meta;
COMMIT;
