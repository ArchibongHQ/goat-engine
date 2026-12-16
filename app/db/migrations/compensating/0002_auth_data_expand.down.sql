-- phase: contract
-- Compensating rollback for 0002_auth_data_expand. Run only to undo the
-- expand before any real data depends on it, on a branch first.
-- rollback note: drops only objects 0002 added and restores the 0001
-- policies. Data written to the new tables is lost; export first if any
-- row matters. After launch this file is history, fixes go forward.
BEGIN;

-- 0002 added this policy only when pgvector was present; drop it so
-- re-applying 0002 after this rollback cannot hit a duplicate policy.
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_tables WHERE tablename = 'bundle_embeddings') THEN
    EXECUTE 'DROP POLICY IF EXISTS bundle_embeddings_service ON bundle_embeddings';
  END IF;
END $$;

DROP TRIGGER IF EXISTS users_column_guard ON users;
DROP FUNCTION IF EXISTS guard_user_columns();
DROP FUNCTION IF EXISTS fixture_lookup(text, text, date, integer);
DROP FUNCTION IF EXISTS quota_spend(uuid, text, bigint, text, text);
DROP TABLE IF EXISTS exclusion_hashes;
DROP TABLE IF EXISTS dsr_requests;
DROP TABLE IF EXISTS telegram_link_tokens;
DROP TABLE IF EXISTS fixture_aliases;
DROP TABLE IF EXISTS fixtures;
DROP TABLE IF EXISTS quota_ledger;

DROP POLICY IF EXISTS users_select ON users;
DROP POLICY IF EXISTS users_insert ON users;
DROP POLICY IF EXISTS users_update ON users;
CREATE POLICY users_own ON users
  USING (id = NULLIF(current_setting('app.user_id', true),'')::uuid
         OR current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (id = NULLIF(current_setting('app.user_id', true),'')::uuid
         OR current_setting('app.role', true) IN ('admin','service'));

DROP POLICY IF EXISTS subscriptions_select ON subscriptions;
DROP POLICY IF EXISTS subscriptions_write ON subscriptions;
CREATE POLICY subscriptions_own ON subscriptions
  USING (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid
         OR current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

ALTER TABLE users DROP COLUMN IF EXISTS email_confirmed_at;
ALTER TABLE users DROP COLUMN IF EXISTS legal_accepted_at;
ALTER TABLE users DROP COLUMN IF EXISTS legal_version;
ALTER TABLE users DROP COLUMN IF EXISTS telegram_id;
ALTER TABLE users DROP COLUMN IF EXISTS role;
ALTER TABLE users DROP COLUMN IF EXISTS settings;
ALTER TABLE users DROP COLUMN IF EXISTS display_name;

COMMIT;
