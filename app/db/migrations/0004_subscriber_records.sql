-- phase: expand
-- Subscriber records for identity, trial, referral, entitlement,
-- payment, support, chat and administrator audit state. One row keeps
-- the exact application document, while collection, record identity
-- and owner stay queryable and protected by forced row security.
-- Apply on a Neon branch first, then main, through the direct
-- connection only after the owner approves the live write.
-- rollback: compensating/0004_subscriber_records.down.sql
BEGIN;

CREATE TABLE subscriber_state_meta (
  id integer PRIMARY KEY CHECK (id = 1),
  version bigint NOT NULL DEFAULT 0 CHECK (version >= 0),
  last_commit_id text CHECK (last_commit_id IS NULL OR length(last_commit_id) BETWEEN 1 AND 80),
  updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO subscriber_state_meta (id, version) VALUES (1, 0);

CREATE TABLE subscriber_records (
  collection text NOT NULL CHECK (length(collection) BETWEEN 1 AND 80),
  record_id text NOT NULL CHECK (length(record_id) BETWEEN 1 AND 200),
  owner_id text NOT NULL CHECK (length(owner_id) BETWEEN 1 AND 200),
  ordinal integer NOT NULL CHECK (ordinal >= 0),
  doc jsonb NOT NULL CHECK (jsonb_typeof(doc) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (collection, record_id)
);
CREATE INDEX subscriber_records_owner_idx
  ON subscriber_records(owner_id, collection, ordinal);
CREATE INDEX subscriber_records_collection_ordinal_idx
  ON subscriber_records(collection, ordinal);

ALTER TABLE subscriber_state_meta ENABLE ROW LEVEL SECURITY;
ALTER TABLE subscriber_state_meta FORCE ROW LEVEL SECURITY;
CREATE POLICY subscriber_state_meta_service ON subscriber_state_meta FOR ALL
  USING (current_setting('app.role', true) IN ('admin', 'service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin', 'service'));

ALTER TABLE subscriber_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE subscriber_records FORCE ROW LEVEL SECURITY;
CREATE POLICY subscriber_records_select ON subscriber_records FOR SELECT
  USING (
    owner_id = NULLIF(current_setting('app.user_id', true), '')
    OR current_setting('app.role', true) IN ('admin', 'service')
  );
CREATE POLICY subscriber_records_write ON subscriber_records FOR ALL
  USING (current_setting('app.role', true) IN ('admin', 'service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin', 'service'));

REVOKE ALL ON subscriber_state_meta, subscriber_records FROM PUBLIC;
GRANT SELECT, UPDATE ON subscriber_state_meta TO goat_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON subscriber_records TO goat_app;

COMMIT;
