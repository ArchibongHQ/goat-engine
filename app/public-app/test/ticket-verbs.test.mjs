// Ticket verbs on the localhost surface: PRD promises 1, 2, 3, 6, 9, 10,
// Q38 deterministic fixture lookup, Q43 bundle contract honesty.
// Synthetic board only. No live bookmaker call, no booking code minted.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-ticket-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: '2026-12-17', generated_at_utc: '2026-12-17T06:00:00Z', codes: {}, slips: [],
}));
const verdict = (eventId, home, away, market, odds, lb_ev) => ({
  eventId, home, away, league: 'Premier League', kickoff_wat: '2026-12-17 20:00:00+01:00',
  verdict: 'SELECTION', market, outcome: 'Yes', odds, c_hat: 70, lb_ev, rationale: 'data backed',
});
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
  date: '2026-12-17',
  verdicts: [
    verdict('sr:match:1', 'Manchester United', 'Chelsea', 'Over 2.5', 1.9, 0.08),
    verdict('sr:match:2', 'Arsenal', 'Liverpool', 'BTTS', 1.8, 0.05),
    verdict('sr:match:3', 'Tottenham Hotspur', 'Everton', 'Over 1.5', 1.5, -0.02),
    { eventId: 'sr:match:4', home: 'Wolves', away: 'Fulham', league: 'Premier League', verdict: 'NO_BET', no_bet_reason: 'thin data' },
  ],
}));

let server, base, token;
before(async () => {
  server = createApp({ env: {}, boardDir: dir });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const reg = await post('/api/auth/register', { email: 'ticket@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }, null);
  token = reg.body.token;
  const co = await post('/api/payments/checkout', { tier: 'odogwu', days: 1, provider: 'paystack' });
  await post('/api/payments/simulate-success', { reference: co.body.checkout.reference }, null);
});
after(() => server.close());
const post = async (path, body, auth = token) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...(auth ? { authorization: `Bearer ${auth}` } : {}) }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};
let seq = 0;
const run = async (tool, args) => {
  const prev = await post('/api/ticket/preview', { tool, args });
  assert.equal(prev.body.status, 'confirm-required', JSON.stringify(prev.body));
  return post('/api/ticket/execute', { tool, args, card: prev.body.card, idempotencyKey: `t${++seq}` });
};

test('anonymous and unentitled callers get no ticket tools', async () => {
  assert.equal((await post('/api/ticket/preview', { tool: 'buildTicket', args: { request: '2 legs' } }, null)).status, 401);
  const reg = await post('/api/auth/register', { email: 'free@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }, null);
  const r = await post('/api/ticket/preview', { tool: 'buildTicket', args: { request: '2 legs' } }, reg.body.token);
  assert.equal(r.status, 403);
  assert.match(r.body.label, /paid plan/i);
});

test('P1 build, P2 split, P6 reshape run on board legs only', async () => {
  const built = await run('buildTicket', { request: 'give me a 2 leg goals ticket' });
  assert.equal(built.body.status, 'ok');
  assert.equal(built.body.result.legCount, 2);
  assert.ok(built.body.result.legs.every((l) => ['sr:match:1', 'sr:match:2', 'sr:match:3'].includes(l.fixtureId)));
  assert.equal(built.body.result.code, null);
  const legs = built.body.result.legs;
  const split = await run('splitSlip', { legs, parts: 2 });
  assert.equal(split.body.result.partCount, 2);
  assert.equal(split.body.result.legsPreserved, true);
  const trimmed = await run('reshapeSlip', { legs, verb: 'trim', target: 1 });
  assert.equal(trimmed.body.result.legCount, 1);
  const risky = await run('reshapeSlip', { legs: [...legs, { fixtureId: 'sr:match:3', fixture: 'Tottenham Hotspur vs Everton', market: 'Over 1.5 Yes', odds: 1.5, lbEv: -0.02 }], verb: 'removeRisky' });
  assert.equal(risky.body.result.legCount, 2);
});

test('invented legs are refused before any charge', async () => {
  const fake = [{ fixtureId: 'sr:match:99', fixture: 'Fake vs Fake', market: 'Over 2.5 Yes', odds: 9.9, lbEv: 0.5 }];
  const prev = await post('/api/ticket/preview', { tool: 'splitSlip', args: { legs: fake, parts: 1 } });
  assert.equal(prev.status, 422);
  assert.equal(prev.body.quotaCharged, 0);
  assert.match(prev.body.label, /not in today's board/i);
});

test('P3 swap needs a priced bundle candidate from the same snapshot', async () => {
  const built = await run('buildTicket', { request: '1 leg ticket' });
  const leg = built.body.result.legs[0];
  const noCand = await post('/api/ticket/preview', { tool: 'swapMarket', args: { leg, candidate: { market: 'Asian Handicap -0.5', odds: 1.95, storyAligned: true }, snapshotId: built.body.snapshotId } });
  assert.equal(noCand.status, 422);
  assert.match(noCand.body.label, /no priced alternative/i);
});

test('P9 screenshot shape and P10 X paste parser stay honest', async () => {
  const shape = await (await fetch(base + '/api/ticket/screenshot-import', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(shape.status, 'shape-only');
  assert.match(shape.label, /OCR pipeline is not wired/i);
  assert.equal(shape.imageStored, false);
  const imp = await run('importSlip', { text: 'Manchester United vs Chelsea Over 2.5 @1.90\nunreadable line', source: 'x-paste' });
  assert.equal(imp.body.result.needsUserConfirm, true);
  assert.equal(imp.body.result.lowConfidence, 1);
  assert.equal(imp.body.result.directXClaim, false);
  assert.match(imp.body.result.copy, /No direct X integration/i);
  assert.equal(imp.body.result.code ?? null, null);
});

test('Q38 fixture lookup resolves aliases deterministically, entitlement inside query', async () => {
  const get = async (q, auth = token) => (await fetch(`${base}/api/ticket/fixtures?q=${encodeURIComponent(q)}`, { headers: auth ? { authorization: `Bearer ${auth}` } : {} })).json();
  const a = await get('man utd');
  const b = await get('man utd');
  assert.deepEqual(a.results, b.results);
  assert.equal(a.results[0].home, 'Manchester United');
  assert.equal((await get('spurs')).results[0].home, 'Tottenham Hotspur');
  const anon = await fetch(`${base}/api/ticket/fixtures?q=arsenal`);
  assert.equal(anon.status, 401);
});

test('Q43 bundle contract is labelled unsigned local, never claimed signed', async () => {
  const r = await (await fetch(base + '/api/ticket/bundle-contract', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(r.signed, false);
  assert.match(r.label, /unsigned local run folder/i);
  assert.match(r.liveGate, /signing keys/i);
  assert.ok(r.snapshotId);
});

test('page carries the ticket tools card with honest X copy', async () => {
  const html = await (await fetch(base + '/')).text();
  assert.match(html, /Ticket tools/);
  assert.match(html, /No direct X integration/i);
  assert.ok(!html.includes('—'), 'no em dash');
});
