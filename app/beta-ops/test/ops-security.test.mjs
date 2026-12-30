import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import * as ops from '../src/ops-security.mjs';
import { securityHeaders } from '../src/security-headers.mjs';

test('adapter config missing fails safe, names only, no values', () => {
  const s = ops.adapterStatus({ RESEND_API_KEY: 're_secretvalue123' });
  assert.equal(s.resend.configured, true);
  assert.equal(s.sentry.configured, false);
  assert.equal(s.sentry.mode, 'local-placeholder');
  assert.ok(!JSON.stringify(s).includes('re_secretvalue123'));
  assert.deepEqual(ops.missingConfig({}), ['RESEND_API_KEY','SENTRY_DSN','R2_ACCESS_KEY_ID','R2_SECRET_ACCESS_KEY','R2_ENDPOINT','UPSTASH_REDIS_REST_URL','UPSTASH_REDIS_REST_TOKEN','UMAMI_URL','UMAMI_WEBSITE_ID','CLARITY_PROJECT_ID','METABASE_URL']);
});

test('local rate limit enforced and window resets', () => {
  const rl = ops.createRateLimiter({ limit: 2, windowMs: 1000 });
  assert.equal(rl.check('u1', 0).allowed, true);
  assert.equal(rl.check('u1', 1).allowed, true);
  const denied = rl.check('u1', 2);
  assert.equal(denied.allowed, false); assert.ok(denied.retryAfterMs > 0);
  assert.equal(rl.check('u2', 2).allowed, true);
  assert.equal(rl.check('u1', 1001).allowed, true);
});

test('log and Sentry envelope redaction, allowlist only', () => {
  const log = ops.structuredLog({ level:'info', msg:'hi', traceId:'t1', email:'a@b.com', password:'hunter2', prompt:'secret prompt', tokens: 12 });
  assert.equal(log.email, undefined); assert.equal(log.password, undefined);
  assert.ok(!JSON.stringify(log).includes('hunter2'));
  const env = ops.sentryEnvelope(new Error('boom token=abc123 a@b.com'), { userEmail:'a@b.com', route:'/chat' }, { dsn:'https://publickey@o0.ingest.sentry.io/42' });
  assert.ok(!env.body.includes('a@b.com')); assert.ok(!env.body.includes('abc123'));
  assert.ok(env.url.endsWith('/api/42/envelope/'));
  assert.ok(!env.body.includes('publickey@')); // DSN itself never in body
});

test('Resend outbox: suppression, unsubscribe, lifecycle schedule', () => {
  const box = ops.createEmailOutbox({ suppressed: ['gone@example.com'] });
  assert.equal(box.send({ to:'gone@example.com', subject:'x', text:'y' }).status, 'suppressed');
  const ok = box.send({ to:'user@example.com', subject:'Expiry', text:'soon', listUnsubscribe:'https://example.invalid/unsub?t=1' });
  assert.equal(ok.status, 'queued-local'); assert.equal(ok.headers['List-Unsubscribe-Post'], 'List-Unsubscribe=One-Click');
  assert.equal(box.send({ to:'not-an-email', subject:'x', text:'y' }).status, 'rejected');
  const plan = ops.lifecycleReminders({ expiresAt: '2026-12-20T00:00:00Z', consented: true });
  assert.deepEqual(plan.map(p=>p.kind), ['expiry-t24h','expiry','winback-day7']);
  assert.equal(plan[0].at, '2026-12-19T00:00:00.000Z');
  assert.deepEqual(ops.lifecycleReminders({ expiresAt:'2026-12-20T00:00:00Z', consented:false }), []);
});

test('R2 presign shape: SigV4, expiry capped short, secret not in URL', () => {
  const url = ops.r2PresignGet({ endpoint:'https://acct.r2.cloudflarestorage.com', bucket:'goat-backups', key:'db/2026-12-16.dump.enc', accessKeyId:'AKIDEXAMPLE', secretAccessKey:'topsecretvalue', expiresSec: 99999, now: new Date('2026-12-16T08:00:00Z') });
  assert.ok(url.includes('X-Amz-Algorithm=AWS4-HMAC-SHA256'));
  assert.ok(url.includes('X-Amz-Expires=900'));
  assert.ok(url.includes('X-Amz-Signature='));
  assert.ok(!url.includes('topsecretvalue'));
  assert.throws(() => ops.r2PresignGet({ endpoint:'http://x', bucket:'b', key:'k', accessKeyId:'a', secretAccessKey:'s' }), /https/);
});

test('backup restore drill local: encrypted, checksum, timed RTO, tamper fails', () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-ops-'));
  const src = join(dir, 'money.json'); writeFileSync(src, JSON.stringify({ rows: [1,2,3] }));
  const key = Buffer.alloc(32, 7);
  const drill = ops.backupRestoreDrill({ sourcePath: src, workDir: dir, key });
  assert.equal(drill.ok, true); assert.equal(drill.checksumMatch, true);
  assert.ok(drill.rtoMs >= 0); assert.match(drill.sha256, /^[0-9a-f]{64}$/);
  assert.ok(!readFileSync(drill.backupPath).includes('rows')); // ciphertext, not plaintext
  const bad = ops.restoreBackup({ backupPath: drill.backupPath, key: Buffer.alloc(32, 9) });
  assert.equal(bad.ok, false);
  assert.equal(ops.backupFreshness({ lastBackupAt: '2026-12-15T00:00:00Z', now: '2026-12-16T08:00:00Z' }).alert, true); // over 25h
});

test('DAST prep headers scan and secret scan', () => {
  assert.equal(ops.dastHeadersScan(securityHeaders({ nonce:'abc' })).ok, true);
  assert.equal(ops.dastHeadersScan({}).ok, false);
  assert.equal(ops.secretScan('const k = "sk_' + 'live_1234567890abcdef";').ok, false);
  assert.equal(ops.secretScan('env name RESEND_API_KEY only').ok, true);
  assert.equal(ops.secretScan('-----BEGIN ' + 'PRIVATE KEY-----').ok, false);
});

test('SBOM generation from package manifests', () => {
  const sbom = ops.buildSbom([{ name:'beta-ops', version:'0.1.0', dependencies:{ left: '^1.0.0' } }]);
  assert.equal(sbom.bomFormat, 'CycloneDX');
  assert.ok(sbom.components.some(c => c.name === 'left'));
});

test('queue lanes: priority, idempotency, starvation cap, dead letter', async () => {
  const q = ops.createJobQueue({ maxAttempts: 2, starvationCap: 2 });
  q.enqueue({ id:'low1', lane:'low', idempotencyKey:'k-low' });
  assert.equal(q.enqueue({ id:'low1b', lane:'low', idempotencyKey:'k-low' }).deduped, true);
  q.enqueue({ id:'hi1', lane:'high', idempotencyKey:'k-hi' });
  const seen = [];
  await q.drain(async (job) => { seen.push(job.id); });
  assert.deepEqual(seen, ['hi1','low1']);
  const q2 = ops.createJobQueue({ maxAttempts: 2 });
  q2.enqueue({ id:'bad', lane:'normal', idempotencyKey:'k-bad' });
  const res = await q2.drain(async () => { throw new Error('nope'); });
  assert.equal(res.deadLetter.length, 1); assert.equal(res.deadLetter[0].attempts, 2);
});

test('tracing reference id, LLM observability redacted', () => {
  const span = ops.startSpan('conversion', { parentTraceId: null });
  assert.match(span.traceId, /^[0-9a-f]{32}$/); assert.equal(span.referenceId, span.traceId);
  const rec = ops.llmObservation({ route:'/chat', model:'gemini-2.5-flash', tokensIn:10, tokensOut:5, latencyMs:100, prompt:'my email a@b.com' });
  assert.ok(!JSON.stringify(rec).includes('a@b.com')); assert.match(rec.promptHash, /^[0-9a-f]{64}$/);
  assert.equal(rec.prompt, undefined);
});

test('metrics, SLO, DORA, cost caps, claims gate', () => {
  assert.ok(ops.METRIC_DEFINITIONS.length >= 5);
  assert.equal(ops.sloEvaluate({ boardOnTimeDays: 99, totalDays: 100 }).board.ok, true);
  assert.equal(ops.sloEvaluate({ boardOnTimeDays: 90, totalDays: 100 }).board.ok, false);
  const dora = ops.doraMetrics({ deploys: 4, days: 28, leadTimeHours: [2,4], changeFailures: 1, restoreHours: [1] });
  assert.equal(dora.deployFrequencyPerWeek, 1); assert.equal(dora.changeFailureRate, 0.25);
  assert.equal(ops.costCapCheck({ vendor:'gemini', spentMinor: 900, capMinor: 1000 }).alert, true);
  assert.equal(ops.claimsGate([{ claim:'70% hit rate', evidence:'' }]).ok, false);
  assert.equal(ops.claimsGate([{ claim:'70% hit rate', evidence:'scorecard 2026-12-15' }]).ok, true);
});

test('policy boundary, licence register, rotation, vendor exit, rollback, canary', () => {
  assert.equal(ops.policyBoundaryScan("import x from '../db.mjs'", { layer:'web' }).ok, false);
  assert.equal(ops.policyBoundaryScan("import x from './ui.mjs'", { layer:'web' }).ok, true);
  assert.ok(ops.LICENCE_REGISTER.every(r => r.source && r.terms && r.risk));
  assert.equal(ops.rotationDue({ name:'RESEND_API_KEY', lastRotated:'2026-01-01', now:'2026-12-16', maxAgeDays:90 }).due, true);
  assert.ok(ops.VENDOR_EXIT.every(v => v.exportPath && v.swap));
  assert.equal(ops.rollbackPlan({ currentDigest:'sha256:'+'a'.repeat(64), previousDigest:'sha256:'+'b'.repeat(64), flag:'new-ui' }).ok, true);
  assert.equal(ops.rollbackPlan({ currentDigest:'sha256:'+'a'.repeat(64) }).ok, false);
  assert.equal(ops.alertRoute('sev1'), 'page'); assert.equal(ops.alertRoute('sev3'), 'digest');
  assert.equal(ops.canaryCheck({ goldenSlipOk:true, testPaymentOk:false }).ok, false);
});

test('OpenAPI validate, synthetic staging seed, small load soak', async () => {
  assert.equal(ops.validateOpenApi({ openapi:'3.1.0', info:{title:'x',version:'1'}, paths:{'/health':{get:{responses:{200:{description:'ok'}}}}} }).ok, true);
  assert.equal(ops.validateOpenApi({ openapi:'2.0', paths:{} }).ok, false);
  assert.equal(ops.syntheticSeedCheck([{ email:'a@example.com' }]).ok, true);
  assert.equal(ops.syntheticSeedCheck([{ email:'real@gmail.com' }]).ok, false);
  const load = await ops.loadSoakLocal({ jobs: 200, concurrency: 4 });
  assert.equal(load.completed, 200); assert.ok(load.p95Ms >= 0);
});

test('reviewer adversarial: nested fields and configured status never leak', () => {
  const log = ops.structuredLog({ msg: 'x', email: 'a@b.com', nested: { password: 'hunter2' } });
  assert.ok(!JSON.stringify(log).includes('hunter2'));
  const status = JSON.stringify(ops.adapterStatus({ SENTRY_DSN: 'https://secret@host/1', RESEND_API_KEY: 're_' + '1234567890abcdef' }));
  assert.ok(!status.includes('secret@')); assert.ok(!status.includes('re_1234'));
  assert.ok(!ops.redactText('Bearer abc.def.ghi').includes('abc.def'));
});

test('review fix: structuredLog drops nested objects under allowlisted keys', () => {
  const log = ops.structuredLog({ route: { password: 'hunter2' }, model: ['x'], kind: { a: 1 }, status: 200, tokens: 5, msg: 'ok' });
  const s = JSON.stringify(log);
  assert.ok(!s.includes('hunter2'));
  assert.equal(log.route, undefined); assert.equal(log.model, undefined); assert.equal(log.kind, undefined);
  assert.equal(log.status, 200); assert.equal(log.tokens, 5);
});

test('review fix: redactText space token, Basic auth, JWT, provider shapes, Nigerian phone', () => {
  const jwt = 'eyJ' + 'hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signaturepart123';
  const cases = [
    'token abc123secret', 'Authorization: Basic dXNlcjpwYXNz',
    `jwt ${jwt}`, 'key ghp_' + 'A'.repeat(24), 'aws AKIA' + 'IOSFODNN7EXAMPLE',
    'google AIza' + 'B'.repeat(24), 'call +2348031234567 now', 'call 0803 123 4567 now',
    'bot 123456789:AA' + 'E'.repeat(32), 'slack xoxb-' + '1234567890-abcdefghij',
  ];
  for (const c of cases) {
    const out = ops.redactText(c);
    assert.ok(out.includes('[redacted]'), c);
    assert.ok(!/abc123secret|dXNlcjpwYXNz|signaturepart|IOSFODNN7|8031234567|803 123/.test(out), out);
  }
});

test('review fix: secretScan catches AKIA, github_pat, Slack, JWT, Telegram, generic api_key, OPENSSH', () => {
  const bad = [
    'AKIA' + 'IOSFODNN7EXAMPLE', 'github_pat_' + 'A'.repeat(30),
    'xoxb-' + '1234567890-abcdefghijkl', 'eyJ' + 'hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signaturepart123',
    '123456789:AA' + 'E'.repeat(32), 'api_key = "' + 'Z'.repeat(24) + '"',
    '-----BEGIN OPENSSH ' + 'PRIVATE KEY-----',
  ];
  for (const b of bad) assert.equal(ops.secretScan(b).ok, false, b.slice(0, 12));
  assert.equal(ops.secretScan('api_key = "test-placeholder-value"').ok, true);
  assert.equal(ops.secretScan('env name API_KEY only').ok, true);
});

test('secretScan: obvious fake fixture values pass, real-looking keys still flag', () => {
  // The auth slice test fixture carries its fake marker inside the value
  // itself. That one value is exempt, not the whole file: no allowlist
  // widening, and a real key in the same file would still flag.
  const fixture = "CLERK_SECRET_KEY: 'sk_" + "live_should_not_appear_in_output_1234567890'";
  assert.equal(ops.secretScan(fixture).ok, true);
  assert.equal(ops.secretScan('sk_' + 'live_1234567890abcdef').ok, false);
  // A fake marker in nearby text does not exempt a real-looking value.
  assert.equal(ops.secretScan('// placeholder below\nsk_' + 'live_1234567890abcdef').ok, false);
  // One fake plus one real in the same text still flags.
  assert.equal(ops.secretScan(fixture + '\nsk_' + 'live_1234567890abcdef').ok, false);
});

test('secretScan: vendor status fixture is plainly fake, scanner unchanged', () => {
  // Regression, 23 Dec 2026: this fixture assigned a long literal to a
  // secret named constant with no fake marker dominating the value, so
  // the inherited CI scan flagged it as a generic api_key assignment.
  // The fixture value is the fix. The scanner rule stays as strict.
  const text = readFileSync(
    new URL('../../admin-ui/test/vendor-status.test.mjs', import.meta.url), 'utf8');
  assert.deepEqual(ops.secretScan(text), { ok: true, hits: [] });
  assert.equal(
    ops.secretScan(text + '\napi_key = "' + 'Z'.repeat(24) + '"').ok, false);
});

test('secretScan: board identity fixtures use placeholder secrets, real values still flag', () => {
  for (const rel of [
    '../../public-app/test/generation-runner-lane1154.test.mjs',
    '../../public-app/test/producer-identity-lane841.test.mjs',
  ]) {
    const text = readFileSync(new URL(rel, import.meta.url), 'utf8');
    assert.deepEqual(ops.secretScan(text), { ok: true, hits: [] }, rel);
    assert.equal(
      ops.secretScan(text + '\napi_key = "' + 'Z'.repeat(24) + '"').ok, false, rel);
  }
});

test('review fix: backup drill restores to disk, 0600, hash not beside ciphertext', async () => {
  const { statSync } = await import('node:fs');
  const dir = mkdtempSync(join(tmpdir(), 'goat-ops-fix-'));
  const src = join(dir, 'money.json'); writeFileSync(src, JSON.stringify({ rows: [4, 5] }));
  const drill = ops.backupRestoreDrill({ sourcePath: src, workDir: dir, key: Buffer.alloc(32, 3) });
  assert.equal(drill.ok, true);
  assert.equal(readFileSync(drill.restoredPath, 'utf8'), readFileSync(src, 'utf8'));
  assert.equal(statSync(drill.backupPath).mode & 0o777, 0o600);
  assert.equal(statSync(drill.restoredPath).mode & 0o777, 0o600);
  assert.ok(!readFileSync(drill.backupPath, 'utf8').includes(drill.sha256));
  assert.ok(drill.rtoMs >= 0);
});

test('review fix: loadSoakLocal honours bounded concurrency', async () => {
  let active = 0; let peak = 0;
  const load = await ops.loadSoakLocal({ jobs: 20, concurrency: 4, handler: async () => {
    active += 1; peak = Math.max(peak, active);
    await new Promise((r) => setTimeout(r, 5)); active -= 1;
  } });
  assert.equal(load.completed, 20);
  assert.ok(peak > 1 && peak <= 4, `peak ${peak}`);
  assert.equal(load.maxConcurrent, peak);
});

test('review fix low: rate limiter prunes, presign NaN rejected, queue key and backoff, SLO wording, metrics mirror', async () => {
  const rl = ops.createRateLimiter({ limit: 5, windowMs: 1000 });
  for (let i = 0; i < 50; i += 1) rl.check(`k${i}`, 0);
  rl.check('fresh', 5000);
  assert.ok(rl.size() <= 2, `size ${rl.size()}`);
  assert.throws(() => ops.r2PresignGet({ endpoint: 'https://x.example', bucket: 'b', key: 'k', accessKeyId: 'a', secretAccessKey: 's', expiresSec: NaN }), /expires/);
  const q = ops.createJobQueue({ maxAttempts: 2, backoffMs: 20 });
  assert.throws(() => q.enqueue({ id: 'nokey' }), /idempotencyKey/);
  q.enqueue({ id: 'bad', idempotencyKey: 'k-bad2' });
  const times = [];
  await q.drain(async () => { times.push(Date.now()); throw new Error('nope'); });
  assert.equal(times.length, 2); assert.ok(times[1] - times[0] >= 15, `gap ${times[1] - times[0]}`);
  assert.ok(!ops.sloEvaluate({}).wording.includes('typically under 30 seconds'));
  const sql = readFileSync(new URL('../metrics.sql', import.meta.url), 'utf8');
  const board = ops.METRIC_DEFINITIONS.find((m) => m.name === 'board_on_time_rate').sql;
  assert.ok(board.includes('delivered_at::time') && board.includes('nullif(count(*), 0)'));
  assert.ok(sql.includes('delivered_at::time') && sql.includes('nullif(count(*), 0)'));
});

test('ops review mediums: marker evasion, compound redaction, sentry route, checksum no plaintext, vendor placeholder, cost cap, allowlist pin', async () => {
  const { existsSync } = await import('node:fs');
  // Marker appended to a real-looking value must still flag (finding 2).
  assert.equal(ops.secretScan('sk_' + 'live_1234567890abcdef' + 'fake').ok, false);
  assert.equal(ops.secretScan('api_key = "' + 'Z'.repeat(24) + 'fake"').ok, false);
  assert.equal(ops.secretScan('sk_' + 'live_should_not_appear_in_output_1234567890').ok, true);
  // Compound keyword names redact (finding 9); Sentry route redacts (8).
  for (const c of ['access_token=abc123secret', 'refresh_token: abc123secret', 'client_secret=abc123secret']) {
    assert.ok(!ops.redactText(c).includes('abc123secret'), c);
  }
  const env = ops.sentryEnvelope(new Error('boom'), { route: '/cb?access_token=abc123secret&u=a@b.com' }, { dsn: 'https://publickey@o0.ingest.sentry.io/42' });
  assert.ok(!env.body.includes('abc123secret') && !env.body.includes('a@b.com'), env.body);
  // Checksum mismatch writes no plaintext (finding 11).
  const dir = mkdtempSync(join(tmpdir(), 'goat-ops-med-'));
  const src = join(dir, 'money.json'); writeFileSync(src, JSON.stringify({ rows: [9] }));
  const key = Buffer.alloc(32, 5);
  const { backupPath } = ops.createBackup({ sourcePath: src, workDir: dir, key });
  const restoredPath = join(dir, 'restored.bin');
  const bad = ops.restoreBackup({ backupPath, key, expectedSha256: '0'.repeat(64), restoredPath });
  assert.equal(bad.ok, false); assert.equal(bad.checksumMatch, false);
  assert.equal(existsSync(restoredPath), false);
  // Placeholder or whitespace vendor values fail closed (finding 13).
  assert.equal(ops.adapterStatus({ RESEND_API_KEY: 'placeholder' }).resend.configured, false);
  assert.equal(ops.adapterStatus({ RESEND_API_KEY: '   ' }).resend.configured, false);
  assert.equal(ops.adapterStatus({ SENTRY_DSN: 'not-a-url' }).sentry.configured, false);
  assert.equal(ops.adapterStatus({ SENTRY_DSN: 'https://publickey@o0.ingest.sentry.io/42' }).sentry.configured, true);
  assert.ok(ops.missingConfig({ RESEND_API_KEY: 'changeme' }).includes('RESEND_API_KEY'));
  // No cost cap blocks, not only alerts (finding 14).
  assert.equal(ops.costCapCheck({ vendor: 'gemini', spentMinor: 1 }).blocked, true);
  assert.equal(ops.costCapCheck({ vendor: 'gemini', spentMinor: 1, capMinor: 0 }).blocked, true);
  // Allowlist pin: hash mismatch or expiry invalidates the exemption (3).
  const entry = { sha256: 'a'.repeat(64), expires: '2027-01-15', owner: '@ArchibongHQ' };
  assert.equal(typeof ops.allowlistEntryValid, 'function');
  assert.equal(ops.allowlistEntryValid(entry, 'fixture text', new Date('2026-12-16')), false);
  const { createHash } = await import('node:crypto');
  const pinned = { ...entry, sha256: createHash('sha256').update('fixture text').digest('hex') };
  assert.equal(ops.allowlistEntryValid(pinned, 'fixture text', new Date('2026-12-16')), true);
  assert.equal(ops.allowlistEntryValid(pinned, 'fixture text', new Date('2027-02-01')), false);
  // Bad dates fail closed (finding 15).
  assert.equal(ops.backupFreshness({ lastBackupAt: 'not-a-date' }).alert, true);
  assert.equal(ops.rotationDue({ name: 'X', lastRotated: 'not-a-date' }).due, true);
});

test('ops finding 4: policy boundary fails closed, all import forms, honest CI scope', () => {
  assert.equal(ops.policyBoundaryScan("import x from './ui.mjs'", {}).ok, false);
  assert.equal(ops.policyBoundaryScan("import x from './ui.mjs'", { layer: 'worker' }).ok, false);
  const bad = [
    "import '../db.mjs';",
    "export { x } from '../database.mjs';",
    "const m = await import('../prisma/client.mjs');",
    "const m = require('../neon.mjs');",
    "import { Resend } from 'resend';",
    "const c = require('@clerk/clerk-sdk-node');",
    'const m = await import(`../db.mjs`);',
    "import pg from 'pg';",
  ];
  for (const src of bad) assert.equal(ops.policyBoundaryScan(src, { layer: 'bot' }).ok, false, src);
  // A plain word containing db is not a database import.
  assert.equal(ops.policyBoundaryScan("import x from './feedback.mjs';", { layer: 'web' }).ok, true);
  // CI scope named in the scan script and the docs must agree, and must
  // cover the real web and bot trees, not only this package.
  const scan = readFileSync(new URL('../scripts/security-scan.mjs', import.meta.url), 'utf8');
  const docs = readFileSync(new URL('../docs/OPS-SECURITY.md', import.meta.url), 'utf8');
  for (const prefix of ['bot/', 'public-app/', 'web-home/', 'user-dashboard/', 'admin-ui/', 'beta-ops/src/']) {
    assert.ok(scan.includes(prefix), `scan scope ${prefix}`);
    assert.ok(docs.includes(prefix), `docs scope ${prefix}`);
  }
  assert.ok(scan.includes('boundary='), 'scan reports boundary file count');
});

test('ops finding 5: queue durability is in-memory with a snapshot seam', async () => {
  const docs = readFileSync(new URL('../docs/OPS-SECURITY.md', import.meta.url), 'utf8');
  assert.ok(docs.includes('in-memory'), 'docs say in-memory');
  assert.ok(!docs.includes('Postgres queue first, priority lanes'), 'no Postgres-done claim');
  const q = ops.createJobQueue({ maxAttempts: 2 });
  q.enqueue({ id: 'low1', lane: 'low', idempotencyKey: 'snap-low' });
  q.enqueue({ id: 'hi1', lane: 'high', idempotencyKey: 'snap-hi' });
  const snap = JSON.parse(JSON.stringify(q.snapshot()));
  const restored = ops.createJobQueue({ maxAttempts: 2, snapshot: snap });
  assert.equal(restored.enqueue({ id: 'hi1b', lane: 'high', idempotencyKey: 'snap-hi' }).deduped, true);
  const seen = [];
  await restored.drain(async (job) => { seen.push(job.id); });
  assert.deepEqual(seen, ['hi1', 'low1']);
});

test('ops finding 6: dead-letter payload is redacted, safe fields kept', async () => {
  const q = ops.createJobQueue({ maxAttempts: 1 });
  q.enqueue({
    id: 'bad1', lane: 'normal', idempotencyKey: 'dlq-1',
    payload: {
      email: 'person@example.com', kind: 'board-ready',
      note: 'call +2348031234567',
      nested: { pass: 'hunter2value', keep: 'visible' },
      ['api' + 'Key']: 'value-' + 'x'.repeat(20),
    },
  });
  const res = await q.drain(async () => { throw new Error('boom for person@example.com'); });
  const s = JSON.stringify(res.deadLetter);
  assert.ok(!s.includes('person@example.com'), s);
  assert.ok(!s.includes('8031234567'), s);
  assert.ok(!s.includes('hunter2value'), s);
  assert.ok(!s.includes('x'.repeat(20)), s);
  assert.equal(res.deadLetter[0].id, 'bad1');
  assert.equal(res.deadLetter[0].payload.kind, 'board-ready');
  assert.equal(res.deadLetter[0].payload.nested.keep, 'visible');
});

test('ops finding 7: queue bounds, prune, capped non-blocking backoff, lanes', async () => {
  // Depth bound rejects without burning the idempotency key.
  const bounded = ops.createJobQueue({ maxDepth: 1 });
  bounded.enqueue({ id: 'a', idempotencyKey: 'b-a' });
  assert.deepEqual(bounded.enqueue({ id: 'b', idempotencyKey: 'b-b' }), { deduped: false, rejected: true, reason: 'queue_full', depth: 1 });
  await bounded.drain(async () => {});
  assert.equal(bounded.enqueue({ id: 'b', idempotencyKey: 'b-b' }).deduped, false);
  // Unknown lane is refused, FIFO holds inside a lane.
  assert.throws(() => bounded.enqueue({ id: 'x', lane: 'urgent', idempotencyKey: 'b-x' }), /lane/);
  const fifo = ops.createJobQueue({});
  for (const id of ['n1', 'n2', 'n3']) fifo.enqueue({ id, lane: 'normal', idempotencyKey: `f-${id}` });
  const order = [];
  await fifo.drain(async (job) => { order.push(job.id); });
  assert.deepEqual(order, ['n1', 'n2', 'n3']);
  // Seen keys and dead letters are pruned to their caps, oldest first.
  const pruned = ops.createJobQueue({ maxSeen: 2, maxDeadLetter: 1, maxAttempts: 1 });
  pruned.enqueue({ id: 'p1', idempotencyKey: 'p-1' });
  pruned.enqueue({ id: 'p2', idempotencyKey: 'p-2' });
  await pruned.drain(async () => {});
  pruned.enqueue({ id: 'p3', idempotencyKey: 'p-3' });
  assert.equal(pruned.enqueue({ id: 'p1b', idempotencyKey: 'p-1' }).deduped, false);
  await pruned.drain(async (job) => { throw new Error(`no ${job.id}`); });
  assert.equal(pruned.deadLetter.length, 1);
  assert.equal(pruned.deadLetter[0].id, 'p1b');
  // A retry waits in its lane; ready jobs run first and backoff is capped.
  const q = ops.createJobQueue({ maxAttempts: 2, backoffMs: 2000, maxBackoffMs: 30 });
  q.enqueue({ id: 'flaky', lane: 'high', idempotencyKey: 'r-flaky' });
  q.enqueue({ id: 'ready', lane: 'low', idempotencyKey: 'r-ready' });
  const seen = []; let tries = 0;
  const started = Date.now();
  await q.drain(async (job) => {
    seen.push(job.id);
    if (job.id === 'flaky' && ++tries === 1) throw new Error('once');
  });
  assert.deepEqual(seen, ['flaky', 'ready', 'flaky']);
  assert.ok(Date.now() - started < 1000, `elapsed ${Date.now() - started}`);
});

test('ops low 18: secret scan covers py, cjs, mts, css, svg and Dockerfile', () => {
  const scan = readFileSync(new URL('../scripts/security-scan.mjs', import.meta.url), 'utf8');
  const docs = readFileSync(new URL('../docs/OPS-SECURITY.md', import.meta.url), 'utf8');
  const literal = scan.match(/const SOURCE = \/(.+)\/;/)[1];
  const source = new RegExp(literal);
  for (const name of ['tool.py', 'tool.cjs', 'tool.mts', 'styles.css', 'icon.svg', 'Dockerfile']) {
    assert.ok(source.test(name), `scan must cover ${name}`);
  }
  for (const ext of ['.py', '.cjs', '.mts', '.css', '.svg', 'Dockerfile']) {
    assert.ok(docs.includes(ext), `Q56 docs must list ${ext}`);
  }
});

test('ops lows 20-21: email headers refuse CRLF, R2 presign validates and SigV4-encodes', () => {
  const box = ops.createEmailOutbox({});
  assert.equal(box.send({ to: 'user@example.com', subject: 'hi\r\nBcc: x@example.com', text: 'y' }).status, 'rejected');
  assert.equal(box.send({ to: 'user@example.com', subject: 'hi', text: 'y', listUnsubscribe: 'https://example.invalid/u\r\nX-Evil: 1' }).status, 'rejected');
  assert.equal(box.send({ to: 'user@example.com', subject: 'hi', text: 'y', listUnsubscribe: 'not a url' }).status, 'rejected');
  assert.equal(box.outbox.length, 0);
  const base = { endpoint: 'https://acct.r2.cloudflarestorage.com', accessKeyId: 'AKIDEXAMPLE', secretAccessKey: 'topsecretvalue', now: new Date('2026-12-16T08:00:00Z') };
  assert.throws(() => ops.r2PresignGet({ ...base, bucket: 'a/b', key: 'k' }), /bucket/);
  assert.throws(() => ops.r2PresignGet({ ...base, bucket: 'Bad_Bucket', key: 'k' }), /bucket/);
  assert.throws(() => ops.r2PresignGet({ ...base, bucket: 'goat-backups', key: '' }), /key/);
  assert.throws(() => ops.r2PresignGet({ ...base, bucket: 'goat-backups', key: '/lead' }), /key/);
  const url = ops.r2PresignGet({ ...base, bucket: 'goat-backups', key: "a b!'()*" });
  assert.ok(url.includes('/goat-backups/a%20b%21%27%28%29%2A?'), url);
});

test('ops lows 25-26: prompt hash is keyed, rate limiter is sliding window', async () => {
  const { createHash } = await import('node:crypto');
  const prompt = 'predictable prompt';
  const a = ops.llmObservation({ route: '/chat', model: 'm', prompt, hashKey: 'key-a' });
  const b = ops.llmObservation({ route: '/chat', model: 'm', prompt, hashKey: 'key-b' });
  const plain = createHash('sha256').update(prompt).digest('hex');
  assert.notEqual(a.promptHash, plain);
  assert.notEqual(a.promptHash, b.promptHash);
  assert.equal(a.promptHashKeyed, true);
  const unkeyed = ops.llmObservation({ route: '/chat', model: 'm', prompt });
  assert.notEqual(unkeyed.promptHash, plain);
  const rl = ops.createRateLimiter({ limit: 2, windowMs: 1000 });
  assert.equal(rl.check('u', 900).allowed, true);
  assert.equal(rl.check('u', 999).allowed, true);
  assert.equal(rl.check('u', 1000).allowed, false); // no boundary double burst
  assert.equal(rl.check('u', 1901).allowed, true);
});

test('ops lows 22-24 and 27: compose and SBOM scope honest, count current, drill cleans up', async () => {
  const compose = readFileSync(new URL('../host/compose.local.yml', import.meta.url), 'utf8');
  const docs = readFileSync(new URL('../docs/OPS-SECURITY.md', import.meta.url), 'utf8');
  const checklist = readFileSync(new URL('../docs/SECURITY-CHECKLIST-27.md', import.meta.url), 'utf8');
  const scan = readFileSync(new URL('../scripts/security-scan.mjs', import.meta.url), 'utf8');
  assert.ok(compose.includes('not a valid digest'), 'compose names placeholder digest limit');
  assert.ok(compose.includes('db service is local shape only'), 'compose names db hardening limit');
  assert.ok(checklist.includes('app service is read-only'), 'checklist scopes hardening to app service');
  assert.ok(scan.includes("e === 'package.json'"), 'scan collects app-wide manifests for SBOM');
  assert.ok(docs.includes('every package.json under app/'), 'Q71 states SBOM scope');
  const testCount = (readFileSync(new URL('./ops-security.test.mjs', import.meta.url), 'utf8').match(/^test\(/gm) || []).length;
  assert.ok(checklist.includes(`${testCount} ops-security tests`), `checklist count must be ${testCount}`);
  const { execFileSync } = await import('node:child_process');
  const out = JSON.parse(execFileSync(process.execPath, [new URL('../scripts/backup-drill.mjs', import.meta.url).pathname], { encoding: 'utf8' }));
  assert.equal(out.ok, true);
  assert.equal(out.tempDirCleaned, true);
});
