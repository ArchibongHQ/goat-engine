// Local proof drills for Q68, Q69, Q88, Q89, Q90, Q92, Q94, Q97 (17 Dec 2026).
// Each test exercises the shipped code property end to end on this
// machine. Nothing here proves a hosted deploy, a real phone, or a
// durable Postgres queue. Those stay gated on buy day.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createJobQueue } from '../beta-ops/src/ops-security.mjs';
import { JobQueue, drain, QUEUE_DECISION } from '../qqueue/infra-obs/src/queue.mjs';
import { tierView, buildReadModelRows, TIERS } from '../qqueue/infra-obs/src/read-models.mjs';
import { TOKENS, cssVariables, contrast } from '../qqueue/ux-eng-legal/src/tokens.mjs';
import { auditHtml, auditTokens, gate } from '../qqueue/ux-eng-legal/src/wcag-gate.mjs';
import { TIERS as I18N_TIERS, GLYPH_TEST, assertAsciiId, nfc, fmtNGN, fmtLagos } from '../qqueue/ux-eng-legal/src/i18n.mjs';
import { STATES, stateCopy, codeFreshness, detectSlipIssues } from '../qqueue/ux-eng-legal/src/states.mjs';
import { makeFlag, flagOn, auditFlags } from '../qqueue/ux-eng-legal/src/flags.mjs';
import { checkSource } from '../qqueue/ux-eng-legal/src/boundary.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');

test('Q68 lanes: high first, starvation cap lets low run, dedupe, DLQ redacts', async () => {
  const q = createJobQueue({ starvationCap: 2, maxAttempts: 2, backoffMs: 1 });
  assert.equal(q.durability, 'in-memory-snapshot-seam');
  q.enqueue({ idempotencyKey: 'low-1', lane: 'low', type: 'bulk' });
  for (let i = 0; i < 5; i++) q.enqueue({ idempotencyKey: `high-${i}`, lane: 'high', type: 'x' });
  assert.deepEqual(q.enqueue({ idempotencyKey: 'high-0', lane: 'high' }), { deduped: true });
  const order = [];
  await q.drain(async (job) => { order.push(job.idempotencyKey); });
  assert.deepEqual(order.slice(0, 2), ['high-0', 'high-1']);
  assert.equal(order[2], 'low-1', 'low lane runs after the starvation cap');
  assert.equal(order.length, 6);
  // Snapshot seam: a restored queue keeps dedupe memory.
  const snap = q.snapshot();
  const restored = createJobQueue({ snapshot: snap });
  assert.deepEqual(restored.enqueue({ idempotencyKey: 'high-0', lane: 'high' }), { deduped: true });
  // Dead letter after max attempts, secrets redacted.
  const bad = createJobQueue({ maxAttempts: 1, backoffMs: 1 });
  bad.enqueue({ idempotencyKey: 'bad-1', lane: 'normal', password: 'hunter2-example' });
  await bad.drain(async () => { throw new Error('boom'); });
  assert.equal(bad.deadLetter.length, 1);
  assert.ok(!JSON.stringify(bad.deadLetter).includes('hunter2-example'));
  assert.throws(() => q.enqueue({ lane: 'high' }), /idempotencyKey/);
  assert.throws(() => q.enqueue({ idempotencyKey: 'z', lane: 'urgent' }), /unknown lane/);
});

test('Q68 reference queue: backoff doubles, dead letter, decision written', async () => {
  let now = 1000;
  const q = new JobQueue({ maxAttempts: 3, baseBackoffMs: 100, now: () => now });
  const a = q.enqueue('send', {}, { idempotencyKey: 'k1' });
  assert.equal(q.enqueue('send', {}, { idempotencyKey: 'k1' }).duplicate, true);
  let job = q.claim();
  q.fail(job.id, new Error('down'));
  assert.equal(job.runAt, 1100);
  now = 1100;
  job = q.claim();
  q.fail(job.id, new Error('down'));
  assert.equal(job.runAt, 1300, 'backoff doubles');
  now = 1300;
  const out = await drain(q, { send: async () => { throw new Error('still down'); } });
  assert.equal(out.stats.dead, 1);
  assert.equal(q.deadLetters()[0].id, a.job.id);
  assert.match(QUEUE_DECISION.inngestTrigger, /sustained queue depth/);
  assert.equal(QUEUE_DECISION.choice, 'postgres-queue-now');
});

test('Q69 read models: exact release second fences picks, trial closed', () => {
  const board = { id: 'b1', publishedAt: '2026-12-17T06:00:00.000Z', picks: [{ id: 1 }, { id: 2 }] };
  assert.equal(tierView(board, 'odogwu', '2026-12-17T06:00:00.000Z').visible, true);
  const early = tierView(board, 'jjc', '2026-12-17T06:00:59.999Z');
  assert.equal(early.visible, false);
  assert.deepEqual(early.picks, [], 'no picks leak before release');
  assert.equal(tierView(board, 'jjc', '2026-12-17T06:01:00.000Z').picks.length, 2);
  assert.equal(tierView(board, 'obong_owo', '2026-12-17T06:00:10.000Z').visible, true);
  const trial = tierView(board, 'free_trial', '2027-01-01T00:00:00.000Z');
  assert.equal(trial.visible, false);
  assert.deepEqual(trial.picks, []);
  assert.throws(() => tierView(board, 'vip', board.publishedAt), /unknown tier/);
  const rows = buildReadModelRows(board);
  assert.equal(rows.length, Object.keys(TIERS).length);
  assert.equal(rows.find((r) => r.tier === 'jjc').releaseAt, '2026-12-17T06:01:00.000Z');
  assert.equal(rows.find((r) => r.tier === 'free_trial').pickCount, 0);
});

test('Q88 tokens: css file is generated output, DTCG matches, contrast holds', () => {
  const css = readFileSync(join(root, 'app/qqueue/ux-eng-legal/tokens.css'), 'utf8');
  assert.equal(css.trim(), cssVariables().trim(), 'tokens.css must equal generated variables');
  const dtcg = JSON.parse(readFileSync(join(root, 'app/qqueue/ux-eng-legal/tokens.dtcg.json'), 'utf8'));
  for (const [name, value] of Object.entries(TOKENS.color)) {
    assert.equal(dtcg.color[name]?.$value, value, `DTCG colour ${name}`);
  }
  assert.equal(dtcg.touch.min.$value, `${TOKENS.touch.min}px`);
  assert.ok(TOKENS.touch.min >= 44);
  for (const [fg, bg] of [['text', 'bg'], ['muted', 'bg'], ['text', 'surface'], ['onAccent', 'accent']]) {
    assert.ok(contrast(TOKENS.color[fg], TOKENS.color[bg]) >= 4.5, `${fg} on ${bg}`);
  }
});

test('Q89 gate: real pages pass, broken page blocked', () => {
  for (const page of ['app/beta-ux/index.html', 'app/admin-ui/index.html', 'app/public-app/index.html']) {
    const html = readFileSync(join(root, page), 'utf8');
    const verdict = gate([...auditHtml(html), ...auditTokens()]);
    assert.equal(verdict.pass, true, `${page}: ${JSON.stringify(verdict.blocking)}`);
  }
  const broken = '<html><body><nav></nav><img src="x.png"><button></button></body></html>';
  const verdict = gate(auditHtml(broken));
  assert.equal(verdict.pass, false);
  const rules = verdict.blocking.map((v) => v.rule).sort();
  assert.deepEqual(rules, ['button-name', 'html-lang', 'img-alt', 'skip-link']);
});

test('Q90 i18n: ASCII ids, diacritic display, NFC, NGN and Lagos time', () => {
  for (const id of Object.keys(I18N_TIERS)) assert.equal(assertAsciiId(id), id);
  assert.throws(() => assertAsciiId('ọbọng'), /ASCII/);
  assert.equal(I18N_TIERS.obong_owo, 'Ọbọñg Owo');
  assert.equal(I18N_TIERS.odogwu, 'Òdógwú');
  const decomposed = 'O\u0323bo\u0303n\u0303g';
  assert.equal(nfc(decomposed), nfc(decomposed).normalize('NFC'));
  assert.equal([...nfc(GLYPH_TEST)].length, 15);
  assert.match(fmtNGN.format(1500), /1,500/);
  // 06:00 UTC is 07:00 in Lagos.
  assert.match(fmtLagos.format(new Date('2026-12-17T06:00:00Z')), /07:00|7:00/);
});

test('Q92 states: catalogue complete with plain copy and reference slot', () => {
  const required = ['void_leg', 'postponed', 'code_expired', 'off_season', 'thin_fixtures',
    'no_board', 'stale_bundle', 'bookmaker_down', 'provider_outage', 'payment_pending',
    'payment_failed', 'paused', 'quota_used', 'empty', 'loading'];
  for (const key of required) {
    const copy = stateCopy(key, 'REF-1');
    assert.ok(copy.title.length > 3 && copy.next.length > 3, key);
    assert.equal(copy.footer, 'Reference: REF-1', key);
    assert.ok(!copy.title.includes('\u2014') && !copy.next.includes('\u2014'), key);
  }
  assert.equal(Object.keys(STATES).length, required.length);
  assert.throws(() => stateCopy('mystery'), /unknown state/);
  assert.equal(codeFreshness(0, 6 * 3600e3 + 1).expired, true);
  assert.equal(codeFreshness(0, 60e3).expired, false);
  const issues = detectSlipIssues([
    { fixture: 'A v B', status: 'void' },
    { fixture: 'C v D', status: 'postponed' },
    { fixture: 'E v F', status: 'live' },
  ]);
  assert.deepEqual(issues.map((i) => i.issue), ['void', 'postponed']);
  assert.ok(issues.every((i) => i.notify));
});

test('Q94 flags: owner and expiry mandatory, cohort monotonic, kill and expiry close', () => {
  const now = Date.parse('2026-12-17T12:00:00Z');
  const relative = (days) => new Date(now + days * 24 * 3600e3).toISOString();
  assert.throws(() => makeFlag({ key: 'x', expiresAt: relative(15) }), /owner/);
  assert.throws(() => makeFlag({ key: 'x', owner: 'ops' }), /expiresAt/);
  assert.throws(() => makeFlag({ key: 'x', owner: 'ops', expiresAt: relative(15), cohortPct: 101 }), /0\.\.100/);
  const users = Array.from({ length: 200 }, (_, i) => `user-${i}`);
  const on = (pct) => users.filter((u) => flagOn(
    makeFlag({ key: 'chat-v2', owner: 'ops', expiresAt: relative(180), cohortPct: pct }), u, now));
  assert.equal(on(0).length, 0);
  assert.equal(on(100).length, 200);
  const ten = new Set(on(10));
  assert.ok([...ten].every((u) => on(50).includes(u)), 'cohort only grows');
  assert.deepEqual(on(50), on(50), 'bucket is deterministic');
  const killed = makeFlag({ key: 'chat-v2', owner: 'ops', expiresAt: relative(180), cohortPct: 100, killSwitch: true });
  assert.ok(users.every((u) => !flagOn(killed, u, now)));
  const expired = makeFlag({ key: 'old', owner: 'ops', expiresAt: relative(-30), cohortPct: 100 });
  assert.ok(users.every((u) => !flagOn(expired, u, now)), 'expired flags fail closed');
  const audit = auditFlags([expired, killed], now);
  assert.equal(audit[0].action, 'remove or renew with owner sign-off');
  assert.equal(audit[0].owner, 'ops');
});

test('Q97 boundary: direct and dynamic imports refused, real web and bot clean', () => {
  assert.equal(checkSource('app/public-app/server.mjs', "import x from './neon-db.mjs'").length, 1);
  assert.equal(checkSource('app/bot/src/x.mjs', "const p = await import('paystack-sdk')").length, 1);
  assert.equal(checkSource('app/public-app/server.mjs', "import { tierView } from '../shared/policy.mjs'").length, 0);
  assert.equal(checkSource('app/backend/server.mjs', "import x from './neon-db.mjs'").length, 0,
    'backend is the shared layer, not fenced');
  const violations = [];
  for (const dir of ['app/public-app', 'app/admin-ui', 'app/bot/src', 'app/user-dashboard', 'app/web-home']) {
    let files = [];
    try { files = readdirSync(join(root, dir)); } catch { continue; }
    for (const file of files) {
      if (!/\.(mjs|js)$/.test(file)) continue;
      const src = readFileSync(join(root, dir, file), 'utf8');
      violations.push(...checkSource(`${dir}/${file}`, src));
    }
  }
  assert.deepEqual(violations, []);
});
