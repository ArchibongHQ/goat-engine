# Persistence adapter B60 (18 Dec 2026)

One durable store seam for the four collections that still live in
the local JSON file or in memory: lifecycle alerts, Code Hub
entries, challenge entries and support threads.

## What landed

- `app/db/src/collection-store.mjs`: one async contract (`list`,
  `put`, `remove`) with three backends. Memory for tests, the local
  file in the exact shape the local db already keeps, and Neon
  through an injected client. A frozen registry maps each domain to
  its local key, its Neon table and its owner field, so table names
  never come from caller input and every value is a bound
  parameter.
- `app/db/migrations/0003_durable_collections.sql`: the four Neon
  tables, one jsonb doc per row so local rows move across with no
  rewrite. Row security is enabled and forced. A user session reads
  only its own rows. Writes, including the delete the account
  erasure path needs, are admin or service only. The compensating
  rollback sits beside the 0002 one.
- `lifecycleAlerts` joined the local db collection list, so a file
  carrying lifecycle rows is shape-checked at boot like the rest.
- `app/db/tests/collection-store.test.mjs`: offline fakes only. No
  key, no network, no send.

## Fail closed rules

- A torn or wrong-shape local file refuses and is left untouched.
- An unconfigured Neon client answers local-placeholder, and the
  adapter treats that as a hard failure. State never looks saved
  when nothing was written.
- Bad domain, missing id, missing owner and oversize rows are
  refused before any write.

## What is still gated

Live proof needs Peter to reconnect Neon and approve the branch
apply of migration 0003, then the deploy wiring at the composition
root. Until then this slice is built and tested offline, not live.
The local file backend has no cross-process lock; it suits the one
localhost writer, and Neon is the concurrency answer at deploy.
