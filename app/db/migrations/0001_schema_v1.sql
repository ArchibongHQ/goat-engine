-- GOAT AI app schema v1 (P1-16; task P1-10/11/13 slice). Local/Neon-ready.
-- No subscriber data until Phase 2 gates clear. Money logic NOT built here:
-- subscriptions is a skeleton (tier/status/period only, no payment fields).
BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;
-- pgvector: available on Neon; guarded so plain local Postgres still migrates.
DO $$ BEGIN
  CREATE EXTENSION IF NOT EXISTS vector;
EXCEPTION WHEN OTHERS THEN
  RAISE NOTICE 'pgvector unavailable locally; vector columns deferred';
END $$;

CREATE TYPE tier AS ENUM ('free_trial','jjc','obong_owo','odogwu');
CREATE TYPE subscription_status AS ENUM ('active','expired','cancelled','suspended');

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  clerk_id text NOT NULL UNIQUE CHECK (length(clerk_id) BETWEEN 3 AND 128),
  email text NOT NULL UNIQUE CHECK (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  age_declared_at timestamptz,               -- 18+ self-declaration slot [COUNSEL]
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz                      -- NDPA erasure: soft-delete then purge job
);

CREATE TABLE subscriptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  tier tier NOT NULL,
  status subscription_status NOT NULL DEFAULT 'active',
  period_start timestamptz NOT NULL,
  period_end timestamptz NOT NULL CHECK (period_end > period_start),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX subscriptions_user_idx ON subscriptions(user_id, status);
-- One active subscription per user.
CREATE UNIQUE INDEX subscriptions_one_active
  ON subscriptions(user_id) WHERE status = 'active';

CREATE TABLE bundles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  schema_version integer NOT NULL CHECK (schema_version >= 1),
  generated_at timestamptz NOT NULL,
  valid_for date NOT NULL,
  payload jsonb NOT NULL,                     -- allowlisted signed-bundle content only
  payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
  signature text NOT NULL,                    -- Ed25519, verified before insert (Slice A)
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (valid_for, payload_sha256)
);
CREATE INDEX bundles_valid_for_idx ON bundles(valid_for DESC);

CREATE TABLE audit_log (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  actor_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  action text NOT NULL CHECK (length(action) BETWEEN 1 AND 128),
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_created_idx ON audit_log(created_at DESC);

-- Embeddings table created only when pgvector present (Neon / local container).
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector') THEN
    EXECUTE 'CREATE TABLE IF NOT EXISTS bundle_embeddings (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      bundle_id uuid NOT NULL REFERENCES bundles(id) ON DELETE CASCADE,
      chunk text NOT NULL,
      embedding vector(1536) NOT NULL)';
  END IF;
END $$;

-- Row-level security: deny by default, per-user isolation in-query (guardrails 9-10).
-- App sets: SET LOCAL app.user_id = '<uuid>'; SET LOCAL app.role = 'user'|'admin'|'service'
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE users FORCE ROW LEVEL SECURITY;
ALTER TABLE subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE subscriptions FORCE ROW LEVEL SECURITY;
ALTER TABLE bundles ENABLE ROW LEVEL SECURITY;
ALTER TABLE bundles FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log FORCE ROW LEVEL SECURITY;

CREATE POLICY users_own ON users
  USING (id = NULLIF(current_setting('app.user_id', true),'')::uuid
         OR current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (id = NULLIF(current_setting('app.user_id', true),'')::uuid
         OR current_setting('app.role', true) IN ('admin','service'));

CREATE POLICY subscriptions_own ON subscriptions
  USING (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid
         OR current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

-- Bundles: any authenticated app session may read; only service writes.
CREATE POLICY bundles_read ON bundles FOR SELECT
  USING (current_setting('app.role', true) IN ('user','admin','service'));
CREATE POLICY bundles_write ON bundles FOR INSERT
  WITH CHECK (current_setting('app.role', true) = 'service');

-- Audit: insert by service/admin, read admin only, never update/delete via policy.
CREATE POLICY audit_insert ON audit_log FOR INSERT
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY audit_read ON audit_log FOR SELECT
  USING (current_setting('app.role', true) = 'admin');

COMMIT;
