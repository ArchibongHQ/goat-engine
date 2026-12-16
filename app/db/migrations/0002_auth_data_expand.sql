-- phase: expand
-- Auth and data wiring: profile/settings, quota ledger, fixture lookup,
-- Telegram link tokens, DSR queue, exclusion hashes, RLS split policies.
-- Expand only: old code keeps working. Contract steps live in
-- compensating/ and run only after this release is live and proven.
-- Apply on a Neon branch first, then main, via DATABASE_URL_DIRECT.
-- rollback: compensating/0002_auth_data_expand.down.sql
BEGIN;

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- App role owns nothing. The app connects as the owner only to SET LOCAL
-- ROLE goat_app inside each transaction (see src/rls.mjs), so RLS and
-- grants bind even though the login role owns the tables.
DO $$ BEGIN
  CREATE ROLE goat_app NOLOGIN;
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
-- Creating a role does not grant membership on older Postgres, and
-- rls.mjs runs SET LOCAL ROLE goat_app from the owner session, so
-- grant membership explicitly. Harmless where it already exists.
GRANT goat_app TO CURRENT_USER;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;

-- Profile, settings, legal gate, one account everywhere.
ALTER TABLE users ADD COLUMN IF NOT EXISTS display_name text CHECK (length(display_name) <= 80);
ALTER TABLE users ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}'::jsonb
  CHECK (jsonb_typeof(settings) = 'object');
ALTER TABLE users ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'viewer'
  CHECK (role IN ('viewer','operator','admin'));
ALTER TABLE users ADD COLUMN IF NOT EXISTS telegram_id text UNIQUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS legal_version text;
ALTER TABLE users ADD COLUMN IF NOT EXISTS legal_accepted_at timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_confirmed_at timestamptz;

-- Append-only quota ledger (Q36 data side). Writes go through
-- quota_spend only; the app role has no INSERT grant, so a user session
-- cannot forge credits. Balance is always derived by summing deltas.
CREATE TABLE quota_ledger (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  idempotency_key text NOT NULL UNIQUE CHECK (length(idempotency_key) BETWEEN 8 AND 200),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  quota text NOT NULL CHECK (length(quota) BETWEEN 1 AND 64),
  delta bigint NOT NULL CHECK (delta <> 0),
  reason text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX quota_ledger_user_idx ON quota_ledger(user_id, quota, created_at);

CREATE OR REPLACE FUNCTION quota_spend(p_user uuid, p_quota text, p_delta bigint,
  p_key text, p_reason text DEFAULT '')
RETURNS TABLE(entry_id uuid, balance bigint, duplicate boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
  existing quota_ledger%ROWTYPE;
  current_balance bigint;
BEGIN
  -- Authorisation inside the function: a user may only spend their own
  -- quota (negative delta). Grants (positive) are service only.
  IF current_setting('app.role', true) IS DISTINCT FROM 'service' THEN
    IF current_setting('app.user_id', true) IS DISTINCT FROM p_user::text OR p_delta > 0 THEN
      RAISE EXCEPTION 'quota_spend_not_authorised';
    END IF;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(p_user::text || ':' || p_quota, 0));
  SELECT * INTO existing FROM quota_ledger WHERE idempotency_key = p_key;
  IF FOUND THEN
    IF existing.user_id <> p_user OR existing.quota <> p_quota OR existing.delta <> p_delta THEN
      RAISE EXCEPTION 'idempotency_key_reused_with_different_payload';
    END IF;
    SELECT COALESCE(sum(delta), 0) INTO current_balance FROM quota_ledger
      WHERE user_id = p_user AND quota = p_quota;
    RETURN QUERY SELECT existing.id, current_balance, true;
    RETURN;
  END IF;
  SELECT COALESCE(sum(delta), 0) INTO current_balance FROM quota_ledger
    WHERE user_id = p_user AND quota = p_quota;
  IF current_balance + p_delta < 0 THEN
    RAISE EXCEPTION 'insufficient_quota';
  END IF;
  INSERT INTO quota_ledger(idempotency_key, user_id, quota, delta, reason)
    VALUES (p_key, p_user, p_quota, p_delta, COALESCE(p_reason, ''))
    RETURNING id INTO entry_id;
  RETURN QUERY SELECT entry_id, current_balance + p_delta, false;
END $$;
REVOKE EXECUTE ON FUNCTION quota_spend(uuid, text, bigint, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION quota_spend(uuid, text, bigint, text, text) TO goat_app;

-- Deterministic fixture lookup (Q38). One fixture universe: source is
-- pinned, other sources enrich through aliases, never add fixtures.
CREATE TABLE fixtures (
  event_id text PRIMARY KEY CHECK (length(event_id) BETWEEN 1 AND 128),
  home text NOT NULL,
  away text NOT NULL,
  league text NOT NULL DEFAULT '',
  level text NOT NULL DEFAULT 'senior' CHECK (level IN ('senior','junior')),
  source text NOT NULL DEFAULT 'sportybet_ng' CHECK (source = 'sportybet_ng'),
  kickoff_at timestamptz NOT NULL,
  search_tsv tsvector GENERATED ALWAYS AS
    (to_tsvector('simple', home || ' ' || away || ' ' || league)) STORED
);
CREATE INDEX fixtures_kickoff_idx ON fixtures(kickoff_at, event_id);
CREATE INDEX fixtures_search_idx ON fixtures USING gin(search_tsv);
CREATE INDEX fixtures_home_trgm_idx ON fixtures USING gin(home gin_trgm_ops);
CREATE INDEX fixtures_away_trgm_idx ON fixtures USING gin(away gin_trgm_ops);

CREATE TABLE fixture_aliases (
  alias text NOT NULL CHECK (length(alias) BETWEEN 1 AND 128),
  event_id text NOT NULL REFERENCES fixtures(event_id) ON DELETE CASCADE,
  PRIMARY KEY (alias, event_id)
);
CREATE INDEX fixture_aliases_trgm_idx ON fixture_aliases USING gin(alias gin_trgm_ops);

CREATE OR REPLACE FUNCTION fixture_lookup(p_query text, p_league text DEFAULT NULL,
  p_day date DEFAULT NULL, p_limit integer DEFAULT 20)
RETURNS TABLE(event_id text, home text, away text, league text,
  kickoff_at timestamptz, score real)
LANGUAGE sql STABLE AS $$
  SELECT f.event_id, f.home, f.away, f.league, f.kickoff_at,
    (ts_rank(f.search_tsv, plainto_tsquery('simple', p_query))
      + GREATEST(similarity(f.home, p_query), similarity(f.away, p_query),
          COALESCE(max(similarity(a.alias, p_query)), 0)))::real AS score
  FROM fixtures f
  LEFT JOIN fixture_aliases a ON a.event_id = f.event_id
  WHERE current_setting('app.role', true) IN ('user','admin','service')
    AND (p_league IS NULL OR f.league = p_league)
    AND (p_day IS NULL OR f.kickoff_at::date = p_day)
    AND (f.search_tsv @@ plainto_tsquery('simple', p_query)
      OR similarity(f.home, p_query) > 0.3
      OR similarity(f.away, p_query) > 0.3
      OR a.alias ILIKE p_query)
  GROUP BY f.event_id, f.home, f.away, f.league, f.kickoff_at, f.search_tsv
  ORDER BY score DESC, kickoff_at, event_id
  LIMIT LEAST(GREATEST(COALESCE(p_limit, 20), 1), 50)
$$;
REVOKE EXECUTE ON FUNCTION fixture_lookup(text, text, date, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fixture_lookup(text, text, date, integer) TO goat_app;

-- Telegram link tokens: hash only, single use enforced by used_at.
CREATE TABLE telegram_link_tokens (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Data-subject requests (Q41): 30 day SLA clock starts at insert.
CREATE TABLE dsr_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  kind text NOT NULL CHECK (kind IN ('export','delete','rectify')),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','done','blocked_legal_hold')),
  due_at timestamptz NOT NULL DEFAULT (now() + interval '30 days'),
  completed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Self-exclusion survives erasure as a hash, never the address itself.
CREATE TABLE exclusion_hashes (
  email_hash text PRIMARY KEY CHECK (email_hash ~ '^[0-9a-f]{64}$'),
  reason text NOT NULL DEFAULT 'self_excluded',
  created_at timestamptz NOT NULL DEFAULT now()
);

-- RLS on every new table, forced, split by command. No DELETE grant
-- anywhere for the app role: erasure runs as owner with audit, and
-- the service FOR ALL policies below stay delete-denied by grant.
ALTER TABLE quota_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE quota_ledger FORCE ROW LEVEL SECURITY;
CREATE POLICY quota_ledger_select ON quota_ledger FOR SELECT
  USING (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid
    OR current_setting('app.role', true) IN ('admin','service'));
-- quota_spend is SECURITY DEFINER, so its INSERT runs as the table
-- owner and forced RLS binds a non-bypass owner: without this policy
-- every spend and grant is refused. goat_app still has no INSERT
-- grant, so the function remains the only write path, and the check
-- binds each row to the caller context or the service role.
CREATE POLICY quota_ledger_insert ON quota_ledger FOR INSERT
  WITH CHECK (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid
    OR current_setting('app.role', true) = 'service');

ALTER TABLE fixtures ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixtures FORCE ROW LEVEL SECURITY;
CREATE POLICY fixtures_select ON fixtures FOR SELECT
  USING (current_setting('app.role', true) IN ('user','admin','service'));
CREATE POLICY fixtures_write ON fixtures FOR ALL
  USING (current_setting('app.role', true) = 'service')
  WITH CHECK (current_setting('app.role', true) = 'service');

ALTER TABLE fixture_aliases ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixture_aliases FORCE ROW LEVEL SECURITY;
CREATE POLICY fixture_aliases_select ON fixture_aliases FOR SELECT
  USING (current_setting('app.role', true) IN ('user','admin','service'));
CREATE POLICY fixture_aliases_write ON fixture_aliases FOR ALL
  USING (current_setting('app.role', true) = 'service')
  WITH CHECK (current_setting('app.role', true) = 'service');

ALTER TABLE telegram_link_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE telegram_link_tokens FORCE ROW LEVEL SECURITY;
CREATE POLICY telegram_tokens_service ON telegram_link_tokens FOR ALL
  USING (current_setting('app.role', true) = 'service')
  WITH CHECK (current_setting('app.role', true) = 'service');

ALTER TABLE dsr_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE dsr_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY dsr_select ON dsr_requests FOR SELECT
  USING (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid
    OR current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY dsr_insert ON dsr_requests FOR INSERT
  WITH CHECK (current_setting('app.role', true) = 'service'
    OR (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid
      AND status = 'open' AND completed_at IS NULL));
CREATE POLICY dsr_update ON dsr_requests FOR UPDATE
  USING (current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

ALTER TABLE exclusion_hashes ENABLE ROW LEVEL SECURITY;
ALTER TABLE exclusion_hashes FORCE ROW LEVEL SECURITY;
CREATE POLICY exclusion_service ON exclusion_hashes FOR ALL
  USING (current_setting('app.role', true) = 'service')
  WITH CHECK (current_setting('app.role', true) = 'service');

-- Close the 0001 holes: FOR ALL policies let a user DELETE their own
-- users/subscriptions rows (DELETE has no WITH CHECK). Split by command.
DROP POLICY users_own ON users;
CREATE POLICY users_select ON users FOR SELECT
  USING (id = NULLIF(current_setting('app.user_id', true),'')::uuid
    OR current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY users_insert ON users FOR INSERT
  WITH CHECK (current_setting('app.role', true) = 'service');
CREATE POLICY users_update ON users FOR UPDATE
  USING (id = NULLIF(current_setting('app.user_id', true),'')::uuid
    OR current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (id = NULLIF(current_setting('app.user_id', true),'')::uuid
    OR current_setting('app.role', true) IN ('admin','service'));

DROP POLICY subscriptions_own ON subscriptions;
CREATE POLICY subscriptions_select ON subscriptions FOR SELECT
  USING (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid
    OR current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY subscriptions_write ON subscriptions FOR ALL
  USING (current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

-- Embeddings table from 0001 had no RLS when pgvector was present.
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_tables WHERE tablename = 'bundle_embeddings') THEN
    EXECUTE 'ALTER TABLE bundle_embeddings ENABLE ROW LEVEL SECURITY';
    EXECUTE 'ALTER TABLE bundle_embeddings FORCE ROW LEVEL SECURITY';
    IF NOT EXISTS (SELECT 1 FROM pg_policies
        WHERE tablename = 'bundle_embeddings'
          AND policyname = 'bundle_embeddings_service') THEN
      EXECUTE 'CREATE POLICY bundle_embeddings_service ON bundle_embeddings FOR ALL
        USING (current_setting(''app.role'', true) = ''service'')
        WITH CHECK (current_setting(''app.role'', true) = ''service'')';
    END IF;
    EXECUTE 'GRANT SELECT, INSERT, UPDATE ON bundle_embeddings TO goat_app';
  END IF;
END $$;

-- Column guard: grants cannot see app.role, so a trigger stops a user
-- session rewriting its own role, Telegram link or legal acceptance.
CREATE OR REPLACE FUNCTION guard_user_columns() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF current_setting('app.role', true) IS DISTINCT FROM 'service' AND (
    NEW.role IS DISTINCT FROM OLD.role
    OR NEW.telegram_id IS DISTINCT FROM OLD.telegram_id
    OR NEW.legal_version IS DISTINCT FROM OLD.legal_version
    OR NEW.legal_accepted_at IS DISTINCT FROM OLD.legal_accepted_at
    OR NEW.email IS DISTINCT FROM OLD.email
    OR NEW.email_confirmed_at IS DISTINCT FROM OLD.email_confirmed_at
    OR NEW.age_declared_at IS DISTINCT FROM OLD.age_declared_at
    OR NEW.clerk_id IS DISTINCT FROM OLD.clerk_id
    OR NEW.deleted_at IS DISTINCT FROM OLD.deleted_at) THEN
    RAISE EXCEPTION 'protected_column_update_refused';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS users_column_guard ON users;
CREATE TRIGGER users_column_guard BEFORE UPDATE ON users
  FOR EACH ROW EXECUTE FUNCTION guard_user_columns();

-- Grants: least privilege per table. Column grant stops a user session
-- rewriting its own role, tier link or legal acceptance.
GRANT SELECT, INSERT, UPDATE ON users TO goat_app;
GRANT SELECT ON subscriptions, bundles, quota_ledger, fixtures, fixture_aliases TO goat_app;
-- Service write policies need matching grants or every service write
-- as goat_app is permission denied. No DELETE grant anywhere.
GRANT INSERT, UPDATE ON subscriptions, fixtures, fixture_aliases TO goat_app;
GRANT INSERT ON bundles TO goat_app;
GRANT INSERT, SELECT ON audit_log TO goat_app;
GRANT SELECT, INSERT, UPDATE ON telegram_link_tokens, dsr_requests TO goat_app;
GRANT SELECT, INSERT ON exclusion_hashes TO goat_app;
REVOKE UPDATE, DELETE ON quota_ledger, audit_log FROM goat_app;
-- audit_log id is an identity sequence. Without this grant every
-- service audit insert as goat_app fails on the sequence.
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO goat_app;

COMMIT;
