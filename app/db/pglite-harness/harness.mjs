// PGlite execution harness for the db migrations. Runs 0001 to 0004, the
// local seed, cross-user RLS checks, quota_spend, fixture_lookup, the
// compensating rollback and re-apply on in-memory PGlite (real Postgres
// WASM). No live Neon, no network database. Not part of npm test: the
// default suite stays zero-dependency. Run it with:
//   cd app/db/pglite-harness && npm install && node harness.mjs
// Exit code 0 only when every check passes.
import { PGlite } from '@electric-sql/pglite';
import { pgcrypto } from '@electric-sql/pglite/contrib/pgcrypto';
import { pg_trgm } from '@electric-sql/pglite/contrib/pg_trgm';
import { readFileSync } from 'node:fs';

// Guard rail: this harness only ever runs on disposable in-memory
// PGlite. If a live-database variable is present, refuse before any
// work, so a copied CI or shell environment can never point the
// proof at a real database. Names only in the message, never values.
const liveDbVars = Object.keys(process.env).filter(
  (k) => k === 'DATABASE_URL' || k.endsWith('_DATABASE_URL') || k.startsWith('NEON_'));
if (liveDbVars.length) {
  console.error(`REFUSED: live database variable(s) set: ${liveDbVars.join(', ')}. ` +
    'Unset them; this harness runs on in-memory PGlite only.');
  process.exit(2);
}

const sql = (p) => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');
const m1 = sql('migrations/0001_schema_v1.sql');
const m2 = sql('migrations/0002_auth_data_expand.sql');
const m3 = sql('migrations/0003_durable_collections.sql');
const m4 = sql('migrations/0004_clerk_email_nullable.sql');
const down4 = sql('migrations/compensating/0004_clerk_email_nullable.down.sql');
const down = sql('migrations/compensating/0002_auth_data_expand.down.sql');
const down3 = sql('migrations/compensating/0003_durable_collections.down.sql');
const down1 = sql('migrations/compensating/0001_schema_v1.down.sql');
const seed = sql('seeds/local_seed.sql');

const U1 = '11111111-1111-4111-8111-111111111111';
const U2 = '22222222-2222-4222-8222-222222222222';
let pass = 0, fail = 0;
function check(name, cond, extra = '') {
  if (cond) { pass++; console.log(`PASS ${pass + fail} ${name}`); }
  else { fail++; console.log(`FAIL ${pass + fail} ${name} ${extra}`); }
}

const db = new PGlite({ extensions: { pgcrypto, pg_trgm } });
await db.waitReady;
const q = async (text, params) => (await db.query(text, params ?? undefined)).rows;
const one = async (text, params) => (await q(text, params))[0];

// Session as goat_app with RLS context, in one transaction.
async function asApp(uid, role, fn) {
  await db.exec('BEGIN');
  try {
    await db.exec('SET LOCAL ROLE goat_app');
    if (uid) await q(`SELECT set_config('app.user_id', $1, true)`, [uid]);
    if (role) await q(`SELECT set_config('app.role', $1, true)`, [role]);
    const out = await fn();
    await db.exec('COMMIT');
    return out;
  } catch (e) { await db.exec('ROLLBACK'); throw e; }
}
async function expectErr(name, uid, role, text, params, pattern) {
  try {
    await asApp(uid, role, () => q(text, params));
    check(name, false, 'no error raised');
  } catch (e) { check(name, pattern.test(e.message), e.message); }
}
const countAs = async (uid, role, text, params) =>
  Number((await asApp(uid, role, () => one(text, params))).n);

// Non-superuser owner simulation: migrations must not rely on bypass.
await db.exec(`CREATE ROLE app_owner NOLOGIN NOSUPERUSER NOBYPASSRLS CREATEROLE`);
await db.exec(`GRANT ALL ON SCHEMA public TO app_owner`);
await db.exec(`GRANT CREATE ON DATABASE postgres TO app_owner`);
await db.exec(`SET ROLE app_owner`);
const owner = await one(`SELECT current_user AS u, rolsuper, rolbypassrls
  FROM pg_roles WHERE rolname = current_user`);
check('migration owner is non-superuser, no bypassrls',
  owner.u === 'app_owner' && owner.rolsuper === false && owner.rolbypassrls === false,
  JSON.stringify(owner));
const ver = await one(`SELECT current_setting('server_version') AS v`);
console.log(`INFO postgres ${ver.v} pglite disposable in-memory`);

await db.exec(m1); check('0001 applies as non-superuser owner', true);
// bundle_embeddings stand-in: pgvector is absent in PGlite, so 0001
// deferred the table. Pre-create it with a text embedding column
// before 0002, so the exact 0002 code that runs on Neon adds the
// forced RLS, the service-only policy and the grants, and the
// per-table matrix below can refuse a user session on it. The real
// vector(1536) column still needs the branch-database CI run.
await db.exec(`CREATE TABLE bundle_embeddings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  bundle_id uuid NOT NULL REFERENCES bundles(id) ON DELETE CASCADE,
  chunk text NOT NULL,
  embedding text NOT NULL)`);
check('bundle_embeddings stand-in created for 0002 policy path', true);
await db.exec(m2); check('0002 applies as non-superuser owner', true);
await db.exec(m3); check('0003 applies as non-superuser owner', true);
await db.exec(m4); check('0004 applies as non-superuser owner', true);
await db.exec(seed); check('seed applies with service context', true);
await db.exec(seed); check('seed re-run applies again', true);
const ownerBlind = Number((await one(`SELECT count(*) AS n FROM users`)).n);
check('owner without context sees 0 users (forced RLS binds owner)', ownerBlind === 0, `n=${ownerBlind}`);
await q(`SELECT set_config('app.role', 'service', false)`);
check('owner with service context sees 2 seed users',
  Number((await one(`SELECT count(*) AS n FROM users`)).n) === 2);
check('seed re-run idempotent: 1 subscription, 1 quota grant, 1 fixture',
  Number((await one(`SELECT count(*) AS n FROM subscriptions`)).n) === 1 &&
  Number((await one(`SELECT count(*) AS n FROM quota_ledger`)).n) === 1 &&
  Number((await one(`SELECT count(*) AS n FROM fixtures`)).n) === 1);
await q(`SELECT set_config('app.role', '', false)`);

const tables = (await q(`SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1`))
  .map((r) => r.tablename);
console.log(`INFO tables ${tables.join(',')}`);
check('all 15 tables created', tables.length === 15, tables.join(','));
check('0003 durable collection tables present',
  ['lifecycle_alerts', 'code_hub_entries', 'challenge_entries', 'support_threads']
    .every((t) => tables.includes(t)), tables.join(','));
const rls = await q(`SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class
  WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'`);
check('RLS enabled and forced on every table',
  rls.every((r) => r.relrowsecurity && r.relforcerowsecurity),
  JSON.stringify(rls.filter((r) => !r.relrowsecurity || !r.relforcerowsecurity)));
check('goat_app owns no tables',
  Number((await one(`SELECT count(*) AS n FROM pg_tables
    WHERE schemaname='public' AND tableowner='goat_app'`)).n) === 0);
// 0003 grants DELETE on the four durable collections only, for the
// erasure path, confined by service-only write policies.
check('goat_app DELETE grant only on the four 0003 collections',
  Number((await one(`SELECT count(*) AS n FROM information_schema.role_table_grants
    WHERE grantee='goat_app' AND privilege_type='DELETE'
      AND table_name NOT IN ('lifecycle_alerts','code_hub_entries',
        'challenge_entries','support_threads')`)).n) === 0 &&
  Number((await one(`SELECT count(*) AS n FROM information_schema.role_table_grants
    WHERE grantee='goat_app' AND privilege_type='DELETE'`)).n) === 4);
check('bundle_embeddings present via stand-in, policy path under test',
  tables.includes('bundle_embeddings'));

// Cross-user RLS as goat_app.
check('user1 sees only own users row',
  await countAs(U1, 'user', `SELECT count(*) AS n FROM users`) === 1);
check('user1 cannot see user2 row',
  await countAs(U1, 'user', `SELECT count(*) AS n FROM users WHERE id=$1`, [U2]) === 0);
check('no context sees 0 users',
  await countAs(null, null, `SELECT count(*) AS n FROM users`) === 0);
await asApp(U1, 'user', () => q(`UPDATE users SET display_name='Seed One Renamed' WHERE id=$1`, [U1]));
check('user1 updates own display_name', true);
await expectErr('user1 role escalation refused by column guard', U1, 'user',
  `UPDATE users SET role='admin' WHERE id=$1`, [U1], /protected_column_update_refused/);
await expectErr('user1 email_confirmed_at rewrite refused', U1, 'user',
  `UPDATE users SET email_confirmed_at=now() WHERE id=$1`, [U1], /protected_column_update_refused/);
await expectErr('user1 age_declared_at rewrite refused', U1, 'user',
  `UPDATE users SET age_declared_at=now() WHERE id=$1`, [U1], /protected_column_update_refused/);
await expectErr('user1 legal_version rewrite refused', U1, 'user',
  `UPDATE users SET legal_version='x' WHERE id=$1`, [U1], /protected_column_update_refused/);
await expectErr('user1 delete own users row denied', U1, 'user',
  `DELETE FROM users WHERE id=$1`, [U1], /permission denied/);
await expectErr('user1 insert users row denied by policy', U1, 'user',
  `INSERT INTO users(clerk_id,email) VALUES ('user_evil_1','evil@example.invalid')`,
  null, /row-level security/);
check('user1 sees own subscription', await countAs(U1, 'user',
  `SELECT count(*) AS n FROM subscriptions`) === 1);
check('user2 sees no subscription of user1', await countAs(U2, 'user',
  `SELECT count(*) AS n FROM subscriptions WHERE user_id=$1`, [U1]) === 0);
await expectErr('user1 insert subscription denied', U1, 'user',
  `INSERT INTO subscriptions(user_id,tier,period_start,period_end)
   VALUES ($1,'odogwu',now(),now()+interval '30 days')`, [U1],
  /row-level security|permission denied/);
check('user1 sees own quota rows', await countAs(U1, 'user',
  `SELECT count(*) AS n FROM quota_ledger`) >= 1);
check('user2 sees none of user1 quota', await countAs(U2, 'user',
  `SELECT count(*) AS n FROM quota_ledger WHERE user_id=$1`, [U1]) === 0);
await expectErr('direct quota_ledger insert as goat_app denied (no grant)', U1, 'user',
  `INSERT INTO quota_ledger(idempotency_key,user_id,quota,delta)
   VALUES ('forge-credit-1',$1,'queries',1000)`, [U1], /permission denied/);
await expectErr('quota_ledger update denied', U1, 'user',
  `UPDATE quota_ledger SET delta=9999 WHERE user_id=$1`, [U1], /permission denied/);

// Service writes with matching grants, bundle and audit sequence.
await asApp(null, 'service', () => q(
  `INSERT INTO bundles(schema_version,generated_at,valid_for,payload,payload_sha256,signature)
   VALUES (1,now(),current_date,'{}'::jsonb,repeat('a',64),'sig')`));
check('service inserts bundle as goat_app', true);
check('user reads bundle', await countAs(U1, 'user',
  `SELECT count(*) AS n FROM bundles`) === 1);
await expectErr('user insert bundle denied', U1, 'user',
  `INSERT INTO bundles(schema_version,generated_at,valid_for,payload,payload_sha256,signature)
   VALUES (1,now(),current_date,'{}'::jsonb,repeat('b',64),'sig')`, null,
  /row-level security|permission denied/);
await asApp(null, 'service', () => q(
  `INSERT INTO audit_log(actor_user_id,action) VALUES ($1,'harness')`, [U1]));
check('service audit insert works', true);
check('user sees 0 audit rows', await countAs(U1, 'user',
  `SELECT count(*) AS n FROM audit_log`) === 0);
check('admin sees audit rows', await countAs(U2, 'admin',
  `SELECT count(*) AS n FROM audit_log`) >= 1);
await expectErr('user audit insert denied', U1, 'user',
  `INSERT INTO audit_log(actor_user_id,action) VALUES ($1,'evil')`, [U1],
  /row-level security/);

// Fixtures, aliases, telegram, exclusion.
check('user reads fixtures', await countAs(U1, 'user',
  `SELECT count(*) AS n FROM fixtures`) === 1);
await expectErr('user insert fixture denied', U1, 'user',
  `INSERT INTO fixtures(event_id,home,away,kickoff_at)
   VALUES ('evil-1','A','B',now())`, null, /row-level security/);
await asApp(null, 'service', () => q(
  `INSERT INTO fixtures(event_id,home,away,league,kickoff_at)
   VALUES ('harness-1','Harness Rovers','Other United','Seed League',now()+interval '2 days')`));
check('service inserts fixture as goat_app', true);
await expectErr('user insert fixture alias denied', U1, 'user',
  `INSERT INTO fixture_aliases(alias,event_id) VALUES ('Evil','seed-fixture-1')`,
  null, /row-level security/);
const hash = 'c'.repeat(64);
await asApp(null, 'service', () => q(
  `INSERT INTO telegram_link_tokens(user_id,token_hash,expires_at)
   VALUES ($1,$2,now()+interval '10 minutes')`, [U1, hash]));
check('service inserts telegram token hash', true);
check('user sees 0 telegram tokens, even own', await countAs(U1, 'user',
  `SELECT count(*) AS n FROM telegram_link_tokens`) === 0);
await expectErr('user insert telegram token denied', U1, 'user',
  `INSERT INTO telegram_link_tokens(user_id,token_hash,expires_at)
   VALUES ($1,$2,now()+interval '10 minutes')`, [U1, 'd'.repeat(64)],
  /row-level security/);
await asApp(null, 'service', () => q(
  `INSERT INTO exclusion_hashes(email_hash) VALUES ($1)`, ['e'.repeat(64)]));
check('service inserts exclusion hash', true);
check('user sees 0 exclusion hashes', await countAs(U1, 'user',
  `SELECT count(*) AS n FROM exclusion_hashes`) === 0);
await expectErr('user insert exclusion hash denied', U1, 'user',
  `INSERT INTO exclusion_hashes(email_hash) VALUES ($1)`, ['f'.repeat(64)],
  /row-level security/);

// DSR insert guard: open requests only.
await asApp(U1, 'user', () => q(
  `INSERT INTO dsr_requests(user_id,kind) VALUES ($1,'export')`, [U1]));
check('user inserts own open DSR', true);
await expectErr('user inserts own done DSR refused', U1, 'user',
  `INSERT INTO dsr_requests(user_id,kind,status) VALUES ($1,'export','done')`,
  [U1], /row-level security/);
await expectErr('user inserts DSR with completed_at refused', U1, 'user',
  `INSERT INTO dsr_requests(user_id,kind,completed_at) VALUES ($1,'export',now())`,
  [U1], /row-level security/);
await expectErr('user inserts DSR for another user refused', U1, 'user',
  `INSERT INTO dsr_requests(user_id,kind) VALUES ($1,'delete')`, [U2],
  /row-level security/);
check('user2 sees none of user1 DSR', await countAs(U2, 'user',
  `SELECT count(*) AS n FROM dsr_requests WHERE user_id=$1`, [U1]) === 0);
const dsrUpd = await asApp(U1, 'user', async () =>
  (await db.query(`UPDATE dsr_requests SET status='done' WHERE user_id=$1`, [U1])).affectedRows);
check('user update DSR affects 0 rows', dsrUpd === 0, `affected=${dsrUpd}`);

// quota_spend: seed balance 100.
const spend = (uid, role, delta, key) => asApp(uid, role, () =>
  one(`SELECT * FROM quota_spend($1,'queries',$2,$3,'harness')`, [uid === null ? U1 : uid, delta, key]));
let r = await asApp(null, 'service', () =>
  one(`SELECT * FROM quota_spend($1,'queries',50,'harness-grant-1','harness')`, [U1]));
check('service grant +50, balance 150', Number(r.balance) === 150 && r.duplicate === false, JSON.stringify(r));
r = await spend(U1, 'user', -30, 'harness-spend-1');
check('user spend -30, balance 120', Number(r.balance) === 120 && r.duplicate === false, JSON.stringify(r));
r = await spend(U1, 'user', -30, 'harness-spend-1');
check('same key repeat is duplicate, balance still 120',
  Number(r.balance) === 120 && r.duplicate === true, JSON.stringify(r));
await expectErr('same key different payload refused', U1, 'user',
  `SELECT * FROM quota_spend($1,'queries',-31,'harness-spend-1','x')`, [U1],
  /idempotency_key_reused_with_different_payload/);
await expectErr('overspend refused, balance floor holds', U1, 'user',
  `SELECT * FROM quota_spend($1,'queries',-999,'harness-spend-2','x')`, [U1],
  /insufficient_quota/);
await expectErr('user spend for another user refused', U1, 'user',
  `SELECT * FROM quota_spend($1,'queries',-1,'harness-spend-3','x')`, [U2],
  /quota_spend_not_authorised/);
await expectErr('user positive grant refused', U1, 'user',
  `SELECT * FROM quota_spend($1,'queries',10,'harness-grant-2','x')`, [U1],
  /quota_spend_not_authorised/);

// fixture_lookup.
const look = await asApp(U1, 'user', () => q(`SELECT * FROM fixture_lookup('Rovers')`));
check('fixture_lookup Rovers returns seed fixture',
  look.some((x) => x.event_id === 'seed-fixture-1'), JSON.stringify(look));
const lookNone = await asApp(null, null, () => q(`SELECT * FROM fixture_lookup('Rovers')`));
check('fixture_lookup with no context returns none', lookNone.length === 0);
const lookLeague = await asApp(U1, 'user', () =>
  q(`SELECT * FROM fixture_lookup('Rovers','No Such League')`));
check('fixture_lookup league filter excludes mismatch', lookLeague.length === 0);

// 0004 Clerk identity and the settings write shape, cross-user.
const clerkRow = await asApp(null, 'service', () =>
  one(`INSERT INTO users (clerk_id) VALUES ('user_clerk_null_1') RETURNING id, email`));
check('service provisions Clerk user with NULL email', Boolean(clerkRow.id) && clerkRow.email === null,
  JSON.stringify(clerkRow));
await asApp(null, 'service', () =>
  q(`INSERT INTO users (clerk_id) VALUES ('user_clerk_null_2')`));
check('second NULL email allowed under unique constraint', true);
await expectErr('duplicate non-null email still refused', null, 'service',
  `INSERT INTO users (clerk_id, email) VALUES ('user_dup_email', 'seed-one@example.invalid')`,
  null, /duplicate key|unique/i);
let down4Refused = false;
try { await db.exec(down4); } catch (e) {
  down4Refused = /email_null_rows_exist/.test(e.message);
  await db.exec('ROLLBACK');
}
check('0004 compensating script raises and changes nothing with NULL emails', down4Refused);
const crossSettings = await asApp(U2, 'user', async () =>
  (await db.query(
    `UPDATE users SET display_name = COALESCE($2, display_name),
       settings = settings || $3::jsonb WHERE id = $1
     RETURNING display_name, settings`,
    [U1, 'Cross User', JSON.stringify({ notifications: false })])).affectedRows);
check('settings update cross-user affects 0 rows', crossSettings === 0,
  `affected=${crossSettings}`);
const ownSettings = await asApp(U1, 'user', async () =>
  (await db.query(
    `UPDATE users SET display_name = COALESCE($2, display_name),
       settings = settings || $3::jsonb WHERE id = $1
     RETURNING display_name, settings`,
    [U1, null, JSON.stringify({ notifications: false })])).affectedRows);
check('settings update own row affects 1 row', ownSettings === 1,
  `affected=${ownSettings}`);
check('no-context settings select returns 0 rows',
  await countAs(null, null, `SELECT count(*) AS n FROM users WHERE id=$1`, [U1]) === 0);

// 0003 durable collections, per table: own select sees the row,
// other and no-context select see nothing, user write refused,
// service write ok.
for (const table of ['lifecycle_alerts', 'code_hub_entries',
  'challenge_entries', 'support_threads']) {
  const id = `harness-${table}`;
  await asApp(null, 'service', () => q(
    `INSERT INTO ${table} (id, owner_id, doc) VALUES ($1, $2, '{}'::jsonb)`, [id, U1]));
  check(`${table}: service write ok, own select sees row`,
    await countAs(U1, 'user', `SELECT count(*) AS n FROM ${table} WHERE id=$1`, [id]) === 1);
  check(`${table}: other user select sees 0`,
    await countAs(U2, 'user', `SELECT count(*) AS n FROM ${table} WHERE id=$1`, [id]) === 0);
  check(`${table}: no-context select sees 0`,
    await countAs(null, null, `SELECT count(*) AS n FROM ${table} WHERE id=$1`, [id]) === 0);
  await expectErr(`${table}: user write refused`, U1, 'user',
    `INSERT INTO ${table} (id, owner_id, doc) VALUES ($1, $2, '{}'::jsonb)`,
    [`${id}-evil`, U1], /row-level security/);
}

// Per-table cross-user matrix: every table, one row owned by user1
// or service-only, read as user2 and with no context. Shared-read
// tables (bundles, fixtures, fixture_aliases) are readable by any
// user session by design and must still refuse no-context reads.
const bundleId = (await asApp(null, 'service', () =>
  one(`SELECT id FROM bundles LIMIT 1`))).id;
await asApp(null, 'service', () => q(
  `INSERT INTO bundle_embeddings(bundle_id, chunk, embedding)
   VALUES ($1, 'chunk', 'stand-in')`, [bundleId]));
check('service inserts bundle_embeddings row', true);
await expectErr('user insert bundle_embeddings denied', U1, 'user',
  `INSERT INTO bundle_embeddings(bundle_id, chunk, embedding)
   VALUES ($1, 'evil', 'x')`, [bundleId], /row-level security/);
const PER_TABLE = [
  // [table, cross-user count sql as user2, params, expected]
  ['users', `SELECT count(*) AS n FROM users WHERE id=$1`, [U1], 0],
  ['subscriptions', `SELECT count(*) AS n FROM subscriptions WHERE user_id=$1`, [U1], 0],
  ['bundles', `SELECT count(*) AS n FROM bundles`, null, 1],
  ['audit_log', `SELECT count(*) AS n FROM audit_log`, null, 0],
  ['bundle_embeddings', `SELECT count(*) AS n FROM bundle_embeddings`, null, 0],
  ['quota_ledger', `SELECT count(*) AS n FROM quota_ledger WHERE user_id=$1`, [U1], 0],
  ['fixtures', `SELECT count(*) AS n FROM fixtures`, null, 2],
  ['fixture_aliases', `SELECT count(*) AS n FROM fixture_aliases`, null, 1],
  ['telegram_link_tokens', `SELECT count(*) AS n FROM telegram_link_tokens`, null, 0],
  ['dsr_requests', `SELECT count(*) AS n FROM dsr_requests WHERE user_id=$1`, [U1], 0],
  ['exclusion_hashes', `SELECT count(*) AS n FROM exclusion_hashes`, null, 0],
  ['lifecycle_alerts', `SELECT count(*) AS n FROM lifecycle_alerts WHERE owner_id=$1`, [U1], 0],
  ['code_hub_entries', `SELECT count(*) AS n FROM code_hub_entries WHERE owner_id=$1`, [U1], 0],
  ['challenge_entries', `SELECT count(*) AS n FROM challenge_entries WHERE owner_id=$1`, [U1], 0],
  ['support_threads', `SELECT count(*) AS n FROM support_threads WHERE owner_id=$1`, [U1], 0],
];
for (const [t, text, params, want] of PER_TABLE) {
  const cross = await countAs(U2, 'user', text, params);
  const anon = await countAs(null, null, `SELECT count(*) AS n FROM ${t}`);
  check(`per-table cross-user ${t}: user2 sees ${want}, no context sees 0`,
    cross === want && anon === 0, `cross=${cross} anon=${anon}`);
}
for (const t of ['lifecycle_alerts', 'code_hub_entries',
  'challenge_entries', 'support_threads'])
  check(`per-table owner read ${t}: user1 sees own row`,
    await countAs(U1, 'user',
      `SELECT count(*) AS n FROM ${t} WHERE owner_id=$1`, [U1]) === 1);

// Rollback and re-apply, still as non-superuser owner.
await db.exec(down); check('compensating rollback applies', true);
check('rollback drops quota_ledger and users.role',
  Number((await one(`SELECT count(*) AS n FROM pg_tables
    WHERE schemaname='public' AND tablename='quota_ledger'`)).n) === 0 &&
  Number((await one(`SELECT count(*) AS n FROM information_schema.columns
    WHERE table_name='users' AND column_name='role'`)).n) === 0);
check('rollback restores users_own policy',
  Number((await one(`SELECT count(*) AS n FROM pg_policies
    WHERE tablename='users' AND policyname='users_own'`)).n) === 1);
await db.exec(m2); check('0002 re-applies after rollback', true);
await db.exec(seed); check('seed re-applies after rollback', true);
r = await asApp(U1, 'user', () =>
  one(`SELECT * FROM quota_spend($1,'queries',-40,'harness-after-rollback','x')`, [U1]));
check('quota_spend works after rollback and re-apply, balance 60',
  Number(r.balance) === 60, JSON.stringify(r));
const look2 = await asApp(U1, 'user', () => q(`SELECT * FROM fixture_lookup('Rovers')`));
check('fixture_lookup works after rollback and re-apply',
  look2.some((x) => x.event_id === 'seed-fixture-1'));

// Full compensating chain in reverse order, then re-apply all.
// Fill the two fake Clerk NULL emails in this disposable harness
// only, so the 0004 guard can restore NOT NULL; its refusal path
// was proved above. Never copy this placeholder fill to a real
// database: the runbook resolves real emails or stops. Owner
// session needs service context cleared first: forced RLS binds
// the owner, and DDL must not depend on a stale setting.
await asApp(null, 'service', () => q(
  `UPDATE users SET email = clerk_id || '@example.invalid' WHERE email IS NULL`));
await q(`SELECT set_config('app.role', '', false)`);
await db.exec(down4); check('0004 compensating rollback applies after NULL emails cleared', true);
await db.exec(down3); check('0003 compensating rollback applies', true);
await db.exec(down); check('0002 compensating rollback applies again', true);
await db.exec(down1); check('0001 compensating rollback applies', true);
check('compensating chain leaves no public tables',
  Number((await one(`SELECT count(*) AS n FROM pg_tables
    WHERE schemaname='public'`)).n) === 0);
await db.exec(m1); check('0001 re-applies after full teardown', true);
await db.exec(`CREATE TABLE bundle_embeddings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  bundle_id uuid NOT NULL REFERENCES bundles(id) ON DELETE CASCADE,
  chunk text NOT NULL,
  embedding text NOT NULL)`);
await db.exec(m2); check('0002 re-applies after full teardown', true);
await db.exec(m3); check('0003 re-applies after full teardown', true);
await db.exec(m4); check('0004 re-applies after full teardown', true);
await db.exec(seed); check('seed re-applies after full teardown', true);
check('per-table cross-user users after teardown re-apply',
  await countAs(U2, 'user',
    `SELECT count(*) AS n FROM users WHERE id=$1`, [U1]) === 0);

console.log(`SUMMARY ${pass}/${pass + fail} checks pass, ${fail} fail`);
await db.close();
process.exit(fail ? 1 : 0);
