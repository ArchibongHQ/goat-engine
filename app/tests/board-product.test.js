import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  BOARD_51_DEFS, CATEGORIES_13, boardFromCodes, signBundle, createBundleConsumer, fingerprint,
  tierReadModel, surfaces, challengeView, codeHubView, rewardsView,
  createConversionAudit, telegramParity, whatsappAutoReply, dashboardView,
} from '../board-product/src/index.js';
import { createChallengeStore } from '../backend/challenge/index.js';
import { createCodeHub } from '../backend/code-hub/src/code-hub.js';
import { LoyaltyLedger } from '../backend/loyalty/src/loyalty.js';
import { createConversionService, createQuotaLedger } from '../conversion/src/service.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../conversion/src/adapter.js';
import { createMappingTable } from '../conversion/src/mapping.js';

const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, {
  selections: [{ fixtureId: 'sr:match:1', home: 'A', away: 'B', market: 'Over 1.5', pick: 'Over 1.5', odds: 1.4, confidence: 0.8, rationale: 'Both sides score often.', labels: [] }],
  feelingLucky: null,
});
const keys = () => generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });

test('51 adopted categories in contract order, empty clean honest', () => {
  assert.equal(CATEGORIES_13.length, 13);
  assert.deepEqual([...CATEGORIES_13], ['Double Pick', 'Steady 5', 'Bold 10',
    'Bold 20', 'Long 50', 'Long 100+', 'Goal Rush', 'Corners Rush 10',
    'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet',
    'Lottery ticket']);
  assert.equal(board.categories.length, 51);
  assert.deepEqual(board.categories.map((c) => c.category),
    BOARD_51_DEFS.map((d) => d.category));
  assert.deepEqual(board.categories.map((c) => c.name),
    BOARD_51_DEFS.map((d) => d.name));
  assert.equal(board.categories.find((c) => c.category === 'steady_2').name,
    'Double Pick');
  assert.equal(board.categories.find((c) => c.category === 'corners_10').name,
    'Corners Rush 10');
  const booked = board.categories.filter((c) => c.code);
  assert.deepEqual(booked.map((c) => [c.category, c.name, c.code, c.layer]), [
    ['NONSENIOR', "Women's, youth & reserve", 'TEST01', 'oracle-native'],
    ['lottery_ticket', 'Lottery ticket', 'TEST40', 'goat-core'],
    ['nonsenior', 'NONSENIOR', 'TEST01', 'goat-optional'],
  ]);
  assert.ok(booked.every((c) => c.loadUrl
    === `https://www.sportybet.com/ng/?shareCode=${c.code}`));
  assert.deepEqual(board.shadowStripped, []);
  assert.deepEqual(board.unknownRows, []);
  for (const c of board.categories.filter((c) => !c.code)) {
    assert.equal(c.status, 'empty');
    assert.match(c.label, /empty.*never padded/i);
  }
});

test('fixture codes are synthetic and labelled, no real booking codes in board-product', () => {
  assert.equal(fixture.synthetic, true);
  assert.match(fixture.code_label, /synthetic/i);
  assert.match(fixture.source, /synthetic/i);
  const booked = board.categories.filter(c => c.code);
  assert.deepEqual(booked.map(c => [c.category, c.code, c.layer]), [
    ['NONSENIOR', 'TEST01', 'oracle-native'],
    ['lottery_ticket', 'TEST40', 'goat-core'],
    ['nonsenior', 'TEST01', 'goat-optional'],
  ]);
  assert.equal(board.categories
    .find((c) => c.category === 'lottery_ticket').legs, 40);
  // Split so this guard never re-commits the real codes it bans.
  const banned = ['KA5' + 'KXH', 'HVU' + '50T'];
  const root = fileURLToPath(new URL('../board-product/', import.meta.url));
  const walk = (dir) => readdirSync(dir, { withFileTypes: true })
    .flatMap(e => e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]);
  for (const file of walk(root)) {
    const text = readFileSync(file, 'utf8');
    for (const code of banned) assert.ok(!text.includes(code), `${file} contains a real booking code`);
  }
});

test('signed bundle: sequence, expiry, key overlap, anti-replay, fingerprint', () => {
  const a = keys(), b = keys();
  const ring = [
    { keyId: 'k1', publicKeyPem: pem(a.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2026-12-20T00:00:00Z' },
    { keyId: 'k2', publicKeyPem: pem(b.publicKey, 'spki'), notBefore: '2026-12-15T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' },
  ];
  const consumer = createBundleConsumer({ keyring: ring });
  const env1 = signBundle({ payload: board, privateKeyPem: pem(a.privateKey, 'pkcs8'), keyId: 'k1', sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z' });
  assert.equal(env1.payload.categories.length, 51);
  assert.equal(env1.fingerprint, fingerprint(env1.payload));
  assert.equal(consumer.consume(env1, { now: '2026-12-16T06:00:00Z' }).payload.date, '2026-12-16');
  assert.throws(() => consumer.consume(env1, { now: '2026-12-16T06:01:00Z' }), /replay|sequence/);
  // overlap: new key also accepted during overlap window
  const env2 = signBundle({ payload: board, privateKeyPem: pem(b.privateKey, 'pkcs8'), keyId: 'k2', sequence: 2, issuedAt: '2026-12-16T07:00:00Z', expiresAt: '2026-12-17T00:00:00Z' });
  assert.ok(consumer.consume(env2, { now: '2026-12-16T08:00:00Z' }));
  // expired bundle and expired key both reject
  const env3 = signBundle({ payload: board, privateKeyPem: pem(b.privateKey, 'pkcs8'), keyId: 'k2', sequence: 3, issuedAt: '2026-12-16T07:00:00Z', expiresAt: '2026-12-16T09:00:00Z' });
  assert.throws(() => consumer.consume(env3, { now: '2026-12-16T10:00:00Z' }), /expired/);
  const env4 = signBundle({ payload: board, privateKeyPem: pem(a.privateKey, 'pkcs8'), keyId: 'k1', sequence: 4, issuedAt: '2026-12-21T07:00:00Z', expiresAt: '2026-12-22T00:00:00Z' });
  assert.throws(() => consumer.consume(env4, { now: '2026-12-21T08:00:00Z' }), /key/);
  // missing rationale / empty booked code reject at sign time (Q43)
  assert.throws(() => signBundle({ payload: { ...board, selections: [{ ...board.selections[0], rationale: '' }] }, privateKeyPem: pem(b.privateKey, 'pkcs8'), keyId: 'k2', sequence: 5, issuedAt: '2026-12-16T07:00:00Z', expiresAt: '2026-12-17T00:00:00Z' }), /rationale/);
});

// Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value.
test('tier fencing: Free Trial 3 odds code one time only; paid tiers fenced by report', () => {
  const free = tierReadModel(board, 'free-trial', { now: '2026-12-16T08:00:00Z' });
  assert.equal(free.pick, null);
  assert.equal(free.slips.length, 0);
  assert.ok(!JSON.stringify(free).includes('TEST40'));
  const revealed = tierReadModel(board, 'free-trial', {
    now: '2026-12-16T08:00:00Z',
    freeTrialSlip: { category: 'three_odds', name: '3 odds', code: 'TEST03', legs: 3 },
    freeTrialRevealState: 'revealed',
  });
  assert.equal(revealed.pick, null);
  assert.deepEqual(revealed.slips.map((x) => x.code), ['TEST03']);
  assert.equal(revealed.board63.length, 63);
  assert.deepEqual(revealed.board63.filter((r) => r.code)
    .map((r) => r.category), ['three_odds']);
  assert.ok(!JSON.stringify(revealed).includes('TEST40'));
  assert.ok(!JSON.stringify(revealed).includes('TEST01'));
  const again = tierReadModel(board, 'free-trial', {
    now: '2026-12-16T08:00:00Z', freeTrialRevealState: 'already-revealed',
  });
  assert.deepEqual(again.slips, []);
  assert.ok(!JSON.stringify(again).includes('TEST03'));
  const jjc = tierReadModel(board, 'jjc', { now: '2026-12-16T08:00:00Z' });
  assert.ok(jjc.slips.some(s => s.code === 'TEST40'));
  assert.equal(jjc.board63.length, 63);
  assert.deepEqual(jjc.board63.filter((r) => r.code).map((r) => r.category),
    ['NONSENIOR', 'lottery_ticket', 'nonsenior']);
  assert.equal(jjc.feelingLucky, undefined);
  assert.equal(jjc.earlyReport, undefined);
  const od = tierReadModel(board, 'odogwu', { now: '2026-12-16T08:00:00Z' });
  assert.ok(od.earlyReport); assert.ok(od.specialist);
  assert.deepEqual(od.specialist.categories.map(c => c.name), ['Goal Rush', 'Corners Rush 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet']);
  assert.equal(od.board63.length, 63);
  assert.equal(od.feelingLucky.code, null);
  assert.equal(od.feelingLucky.loadUrl, null);
  assert.equal(od.feelingLucky.legs, 0);
  assert.equal(od.feelingLucky.status, 'whatsapp_only');
  assert.ok(od.bookmakerWall.length >= 8);
  assert.ok(od.bookmakerWall.every(x => x.liveCalls === 'gated-mock-only'));
  assert.throws(() => tierReadModel(board, 'nope'), /tier/);
});

test('honest surfaces: xG, calibration, shadow, harm, models, registry, ledger, review, loop', () => {
  const s = surfaces({
    xg: { covered: 0, total: 600 }, calibration: { scoredDays: 9, bins: [{ claimed: 0.7, hits: 36, settled: 51 }] },
    corners: { scoredDays: 9, requiredDays: 30 }, goalsRich: { harm: null, settled: 0 },
    models: [{ name: 'NB corners', shadow: true }, { name: 'Dixon-Coles', shadow: true }],
    hypotheses: [{ id: 'H1', status: 'kept', revalidated: true }],
    ledger: [{ date: '2026-12-15', fingerprint: 'abc', scored: 51, hits: 36 }],
    review: [{ id: 'R1', status: 'implemented' }], karpathy: { keeps: 12, decisive: 2740, verifier: false },
  });
  assert.match(s.xg.label, /Not publicly available|0 of 600/);
  assert.match(s.calibration.label, /interim/i); assert.equal(s.calibration.bins[0].hitRate, 36 / 51);
  assert.match(s.corners.label, /Corners 10 is a specialist category/); assert.equal(s.corners.shadow, false); assert.match(s.goalsRich.label, /INSUFFICIENT/);
  assert.ok(s.models.every(m => m.shadow)); assert.equal(s.hypotheses[0].verifier, false);
  assert.equal(s.ledger.scoredShare, 1); assert.equal(s.review.open, 0);
  assert.equal(s.karpathy.verifier, false);
});

test('challenge five categories, one entry, lock, empty leaderboard no invented winners', () => {
  const store = createChallengeStore({ now: () => new Date('2026-12-16T08:00:00Z') });
  const view = challengeView(store, { at: '2026-12-16T08:00:00Z' });
  assert.equal(view.categories.length, 5);
  assert.deepEqual(view.leaderboard.rows, []);
  assert.match(view.prize.label, /gated/i);
  const leg = { eventId: 'f1', selection: 'Over 1.5', odds: 2.5, kickoffAt: '2026-12-16T12:00:00Z' };
  const entry = { userId: 'u1', tier: 'jjc', legs: [leg, { ...leg, eventId: 'f2' }] };
  assert.equal(store.submit(entry).ok, true);
  const dup = store.submit(entry); assert.equal(dup.ok, false); assert.match(JSON.stringify(dup.errors), /one .* entry|category/i);
});

test('code hub compulsory bookmaker, today only, report', () => {
  const hub = createCodeHub({ now: () => Date.parse('2026-12-16T08:00:00Z') });
  assert.throws(() => hub.submit({ submitterId: 'u1', category: '3-odds', code: 'ABC123' }), /bookmaker/i);
  const e = hub.submit({ submitterId: 'u1', bookmaker: 'SportyBet', category: '3-odds', code: 'ABC123' });
  assert.equal(codeHubView(hub).entries[0].code, 'ABC123');
  hub.report(e.id, { reporterId: 'u2', reason: 'wrong-code' });
  assert.equal(codeHubView(hub).entries[0].reportCount, 1);
});

test('loyalty earn redeem expiry via rewards view', () => {
  const ledger = new LoyaltyLedger({ now: () => Date.parse('2026-12-16T08:00:00Z') });
  ledger.setPaidStatus({ userId: 'u1', paid: true, at: Date.parse('2026-12-16T08:00:00Z'), idempotencyKey: 'p1' });
  ledger.earn({ userId: 'u1', action: 'daily_checkin', at: Date.parse('2026-12-16T08:00:00Z'), idempotencyKey: 'e1' });
  assert.throws(() => ledger.redeem({ userId: 'u1', itemId: 'jjc_day', at: Date.parse('2026-12-16T08:00:00Z'), idempotencyKey: 'r1' }), /balance|points|insufficient/i);
  const before = rewardsView(ledger, 'u1', { at: Date.parse('2026-12-16T08:00:00Z') });
  assert.ok(before.balance > 0);
  assert.ok(Array.isArray(before.catalogue) && before.catalogue.length > 0);
  assert.ok('balance' in before && 'expiryNote' in before);
});

test('conversion per-leg partial failure, audit, sandbox kill switch mock only', async () => {
  const registry = createAdapterRegistry();
  registry.register(createLocalStubAdapter({ bookmaker: 'Bet9ja', availableMarkets: ['Over/Under'] }));
  const svc = createConversionService({ mappingTable: createMappingTable({ version: 1, entries: [{ sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja', sourceMarket: 'Total', targetMarket: 'Over/Under', equivalence: 'equivalent', flags: [] }] }), registry, quotaLedger: createQuotaLedger({ u1: 5 }), sleeper: async () => {}, minDelayMs: 0 });
  const audit = createConversionAudit({ service: svc, liveCallsEnabled: false });
  const out = await audit.convert({ userId: 'u1', idempotencyKey: 'c1', sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja', authMode: 'logged-out', legs: [
    { fixtureId: 'f1', market: 'Total', selection: 'Over 1.5' },
    { fixtureId: 'f2', market: 'Corners', selection: 'Over 8.5' },
  ] });
  assert.equal(out.status, 'partial');
  assert.equal(out.audit.legs.length, 2);
  assert.equal(out.audit.oddsMove, null);
  assert.equal(out.audit.liveCalls, 'gated-mock-only');
  assert.equal(out.code, null);
  await assert.rejects(() => audit.convert({ userId: 'u1', idempotencyKey: 'c2', sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja', authMode: 'logged-out', credentials: {}, legs: [{ fixtureId: 'f1', market: 'Total', selection: 'Over' }] }), /credential/);
});

test('telegram parity contract, webhook dedupe, failure behaviour, whatsapp shape', () => {
  const tg = telegramParity({ board, secretToken: 's3cret-local', killSwitch: { enabled: false } });
  assert.equal(tg.webhook({ headers: {}, update: { update_id: 1, message: { chat: { id: 9 }, text: '/today' } }, tier: 'jjc' }).status, 401);
  const ok = tg.webhook({ headers: { 'x-telegram-bot-api-secret-token': 's3cret-local' }, update: { update_id: 2, message: { chat: { id: 9 }, text: '/slips' } }, tier: 'jjc' });
  assert.match(ok.reply, /TEST40/);
  assert.match(ok.reply, /NONSENIOR: TEST01/);
  assert.match(ok.reply, /Women's, youth & reserve: TEST01/);
  assert.equal(tg.webhook({ headers: { 'x-telegram-bot-api-secret-token': 's3cret-local' }, update: { update_id: 2, message: { chat: { id: 9 }, text: '/slips' } }, tier: 'jjc' }).deduped, true);
  const free = tg.webhook({ headers: { 'x-telegram-bot-api-secret-token': 's3cret-local' }, update: { update_id: 3, message: { chat: { id: 9 }, text: '/slips' } }, tier: 'free-trial' });
  assert.ok(!free.reply.includes('TEST40'));
  assert.deepEqual(tg.onSendFailure({ errorCode: 403 }), { unreachable: true, fallback: 'email', retry: false });
  const wa = whatsappAutoReply({ text: 'today' });
  assert.equal(wa.status, 'shape-only-gated'); assert.ok(wa.reply);
  const dash = dashboardView(board, 'obong-owo', { now: '2026-12-16T08:00:00Z', history: [{ date: '2026-12-15', hits: 36, settled: 51 }] });
  assert.ok(dash.today && dash.slips && 'feelingLucky' in dash && dash.history[0].hitRate === 36 / 51);
  assert.equal(dash.board63.length, 63);
  assert.equal(dash.feelingLucky.code, null);
  assert.equal(dash.feelingLucky.legs, 0);
});
