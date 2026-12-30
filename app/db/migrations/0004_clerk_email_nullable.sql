-- phase: expand
-- Clerk identity: a Clerk principal carries no trusted email, so a
-- service insert of a Clerk user by clerk_id alone must not fail on
-- email. Email stays unique when present; Postgres allows many
-- NULLs under a unique constraint. No placeholder email anywhere.
-- Apply on a Neon branch first, then main, via DATABASE_URL_DIRECT,
-- only after approval for the live write.
-- rollback: compensating/0004_clerk_email_nullable.down.sql
BEGIN;

ALTER TABLE users ALTER COLUMN email DROP NOT NULL;

COMMIT;
