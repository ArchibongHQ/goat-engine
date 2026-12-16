-- phase: expand
-- Q22, Q35, Q34 placeholder migration. Not applied anywhere.
-- Apply only after hosting and the database exist, through the normal
-- migration runner, with the RLS guard in src/index.mjs wired in.

CREATE TABLE IF NOT EXISTS billing_audit (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  id uuid NOT NULL UNIQUE,
  idempotency_key text NOT NULL UNIQUE,
  type text NOT NULL,
  user_id text NOT NULL,
  amount_kobo bigint NOT NULL CHECK (amount_kobo >= 0),
  currency text NOT NULL DEFAULT 'NGN',
  ref text,
  corrects uuid REFERENCES billing_audit (id),
  meta jsonb NOT NULL DEFAULT '{}'::jsonb,
  prev_hash text NOT NULL,
  hash text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS quota_ledger (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  idempotency_key text NOT NULL UNIQUE,
  user_id text NOT NULL,
  quota text NOT NULL,
  delta bigint NOT NULL CHECK (delta <> 0),
  reason text NOT NULL DEFAULT '',
  prev_hash text NOT NULL,
  hash text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Append-only enforcement: the app role gets INSERT and SELECT only.
-- REVOKE UPDATE, DELETE ON billing_audit, quota_ledger FROM app_role;

ALTER TABLE billing_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_audit FORCE ROW LEVEL SECURITY;
CREATE POLICY billing_audit_own_rows ON billing_audit
  USING (user_id = current_setting('app.user_id', true))
  WITH CHECK (user_id = current_setting('app.user_id', true));

ALTER TABLE quota_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE quota_ledger FORCE ROW LEVEL SECURITY;
CREATE POLICY quota_ledger_own_rows ON quota_ledger
  USING (user_id = current_setting('app.user_id', true))
  WITH CHECK (user_id = current_setting('app.user_id', true));
