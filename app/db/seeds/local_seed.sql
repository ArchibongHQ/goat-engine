-- LOCAL ONLY seed. Fake users for local and Neon branch testing.
-- Never run against the live database: no subscriber data lives there
-- until launch gates clear. Idempotent: safe to re-run.
BEGIN;

-- Seed inserts run as the owner under forced RLS, so set the service
-- context transaction-locally or the users and quota inserts are
-- refused on any non-bypass owner (plain Postgres, Neon branch).
SELECT set_config('app.role', 'service', true);

INSERT INTO users(id, clerk_id, email, age_declared_at, display_name, role, legal_version, legal_accepted_at)
VALUES
  ('11111111-1111-4111-8111-111111111111', 'user_local_seed_1', 'seed-one@example.invalid', now(), 'Seed One', 'viewer', '2026-12-draft', now()),
  ('22222222-2222-4222-8222-222222222222', 'user_local_seed_2', 'seed-two@example.invalid', now(), 'Seed Two', 'admin', '2026-12-draft', now())
ON CONFLICT (id) DO NOTHING;

INSERT INTO subscriptions(user_id, tier, status, period_start, period_end)
VALUES ('11111111-1111-4111-8111-111111111111', 'jjc', 'active', now(), now() + interval '30 days')
ON CONFLICT DO NOTHING;

INSERT INTO quota_ledger(idempotency_key, user_id, quota, delta, reason)
VALUES ('seed-grant-0001', '11111111-1111-4111-8111-111111111111', 'queries', 100, 'local seed grant')
ON CONFLICT (idempotency_key) DO NOTHING;

INSERT INTO fixtures(event_id, home, away, league, kickoff_at)
VALUES ('seed-fixture-1', 'Seed Rovers', 'Example United', 'Seed League', now() + interval '1 day')
ON CONFLICT (event_id) DO NOTHING;

INSERT INTO fixture_aliases(alias, event_id)
VALUES ('Rovers', 'seed-fixture-1')
ON CONFLICT (alias, event_id) DO NOTHING;

COMMIT;
