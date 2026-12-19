-- phase: contract
-- Compensating rollback for 0004_clerk_email_nullable. Run only to
-- undo the expand, on a branch first. Restores NOT NULL only when
-- no NULL email exists; otherwise it raises and changes nothing,
-- because backfilling a placeholder email would invent identity.
-- rollback note: after launch this file is history, fixes go forward.
BEGIN;

-- Forced RLS hides every users row without context, so set the
-- service context first or the NULL check below sees nothing.
SELECT set_config('app.role', 'service', true);

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM users WHERE email IS NULL) THEN
    RAISE EXCEPTION 'email_null_rows_exist: cannot restore NOT NULL';
  END IF;
END $$;

ALTER TABLE users ALTER COLUMN email SET NOT NULL;

COMMIT;
