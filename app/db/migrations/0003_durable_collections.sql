-- phase: expand
-- B60 durable collections: lifecycle alerts, Code Hub entries,
-- challenge entries and support threads move from the local JSON
-- file to Neon behind app/db/src/collection-store.mjs. One jsonb
-- doc per row keeps the exact local row shape, so the adapter is a
-- backend swap, not a data rewrite. Expand only: old code keeps
-- working. Apply on a Neon branch first, then main, via
-- DATABASE_URL_DIRECT, only after Peter approves the live write.
-- rollback: compensating/0003_durable_collections.down.sql
BEGIN;

-- owner_id is text, not a users foreign key: local account ids are
-- text (usr_...) until the Clerk to Neon user mapping lands, and a
-- foreign key now would refuse every migrated local row. The RLS
-- owner check compares text to the app.user_id setting as text.
CREATE TABLE lifecycle_alerts (
  id text PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
  owner_id text NOT NULL CHECK (length(owner_id) BETWEEN 1 AND 200),
  doc jsonb NOT NULL CHECK (jsonb_typeof(doc) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE code_hub_entries (
  id text PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
  owner_id text NOT NULL CHECK (length(owner_id) BETWEEN 1 AND 200),
  doc jsonb NOT NULL CHECK (jsonb_typeof(doc) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE challenge_entries (
  id text PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
  owner_id text NOT NULL CHECK (length(owner_id) BETWEEN 1 AND 200),
  doc jsonb NOT NULL CHECK (jsonb_typeof(doc) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE support_threads (
  id text PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
  owner_id text NOT NULL CHECK (length(owner_id) BETWEEN 1 AND 200),
  doc jsonb NOT NULL CHECK (jsonb_typeof(doc) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX lifecycle_alerts_owner_idx ON lifecycle_alerts(owner_id);
CREATE INDEX code_hub_entries_owner_idx ON code_hub_entries(owner_id);
CREATE INDEX challenge_entries_owner_idx ON challenge_entries(owner_id);
CREATE INDEX support_threads_owner_idx ON support_threads(owner_id);

-- RLS enabled and forced on all four, same posture as 0002. A user
-- session reads only its own rows. Writes, including the delete the
-- account erasure path needs, are service or admin only, so a user
-- session can never forge, edit or drop another account row. No
-- context at all reads and writes nothing.
ALTER TABLE lifecycle_alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE lifecycle_alerts FORCE ROW LEVEL SECURITY;
CREATE POLICY lifecycle_alerts_select ON lifecycle_alerts FOR SELECT
  USING (owner_id = NULLIF(current_setting('app.user_id', true),'')
    OR current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY lifecycle_alerts_write ON lifecycle_alerts FOR ALL
  USING (current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

ALTER TABLE code_hub_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE code_hub_entries FORCE ROW LEVEL SECURITY;
CREATE POLICY code_hub_entries_select ON code_hub_entries FOR SELECT
  USING (owner_id = NULLIF(current_setting('app.user_id', true),'')
    OR current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY code_hub_entries_write ON code_hub_entries FOR ALL
  USING (current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

ALTER TABLE challenge_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE challenge_entries FORCE ROW LEVEL SECURITY;
CREATE POLICY challenge_entries_select ON challenge_entries FOR SELECT
  USING (owner_id = NULLIF(current_setting('app.user_id', true),'')
    OR current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY challenge_entries_write ON challenge_entries FOR ALL
  USING (current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

ALTER TABLE support_threads ENABLE ROW LEVEL SECURITY;
ALTER TABLE support_threads FORCE ROW LEVEL SECURITY;
CREATE POLICY support_threads_select ON support_threads FOR SELECT
  USING (owner_id = NULLIF(current_setting('app.user_id', true),'')
    OR current_setting('app.role', true) IN ('admin','service'));
CREATE POLICY support_threads_write ON support_threads FOR ALL
  USING (current_setting('app.role', true) IN ('admin','service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin','service'));

REVOKE ALL ON lifecycle_alerts, code_hub_entries, challenge_entries,
  support_threads FROM PUBLIC;
-- DELETE is granted here, unlike 0002, because the adapter remove
-- path is the account erasure route for these four collections.
-- The write policies above still confine it to admin or service.
GRANT SELECT, INSERT, UPDATE, DELETE ON lifecycle_alerts,
  code_hub_entries, challenge_entries, support_threads TO goat_app;

COMMIT;
