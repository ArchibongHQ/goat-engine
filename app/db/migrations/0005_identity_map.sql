-- phase: expand
-- Row security identity map. External sign-in subject, application
-- owner identifier and Neon universally unique identifier are three
-- different identities. This table binds them exactly once so a later
-- direct user-role read can prove which application owner the row
-- security context represents. Service and administrator snapshot
-- writes do not depend on this table until cutover counts prove every
-- application owner is mapped exactly once.
-- Apply on a Neon branch first, then main, through the direct
-- connection only after the owner approves the live write.
-- rollback: compensating/0005_identity_map.down.sql
BEGIN;

CREATE TABLE identity_map (
  external_subject text PRIMARY KEY
    CHECK (length(external_subject) BETWEEN 1 AND 200),
  app_owner_id text NOT NULL UNIQUE
    CHECK (length(app_owner_id) BETWEEN 1 AND 200),
  neon_user_id uuid NOT NULL UNIQUE,
  role text NOT NULL CHECK (role IN ('user', 'admin', 'service')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE identity_map ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity_map FORCE ROW LEVEL SECURITY;

CREATE POLICY identity_map_select ON identity_map FOR SELECT
  USING (
    neon_user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
    OR current_setting('app.role', true) IN ('admin', 'service')
  );

CREATE POLICY identity_map_write ON identity_map FOR ALL
  USING (current_setting('app.role', true) IN ('admin', 'service'))
  WITH CHECK (current_setting('app.role', true) IN ('admin', 'service'));

REVOKE ALL ON identity_map FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE, DELETE ON identity_map TO goat_app;

COMMIT;
