// BG-01 and BG-06 ledger-fed guardrails, 19 Dec 2026. The signed-in
// check builds today loss, losing run and recent bets from the own
// subscriber ledger and the saved limits, never from numbers the
// caller supplies in the guardrail request. Guest supplied-number
// routes stay as they are. Localhost proof only, stays BUILT.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {}, now: () => new Date('2026-12-19T09:00:00Z') });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
let seq = 0;
const register = async () => {
  seq += 1;
  const r = await call('/api/auth/register', { method: 'POST',
    body: { email: `guard${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(r.status, 201, JSON.stringify(r.body));
  return r.body.token;
};
const settle = async (token, code, stakeNaira, result) => {
  const add = await call('/api/dashboard/bankroll', { method: 'POST', token,
    body: { code, bookmaker: 'Book', stakeNaira, combinedOdds: 2 } });
  assert.equal(add.status, 201, JSON.stringify(add.body));
  const done = await call('/api/dashboard/bankroll/settle',
    { method: 'POST', token, body: { id: add.body.entry.id, result } });
  assert.equal(done.status, 200, JSON.stringify(done.body));
};
const saveLimits = async (token) => {
  const r = await call('/api/dashboard/settings', { method: 'POST', token,
    body: { bankrollNaira: 50000, guardrailUnitPct: 1,
      guardrailDailyLossLimitPct: 5 } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return r.body;
};

test('BG01/BG06: ledger losing run and today loss pause the stake, caller supplies neither', async () => {
  const token = await register();
  const saved = await saveLimits(token);
  assert.equal(saved.settings.bankrollNaira, 50000);
  assert.equal(saved.settings.guardrailUnitPct, 1);
  assert.equal(saved.settings.guardrailDailyLossLimitPct, 5);
  await settle(token, 'LOSS-ONE', 1000, 'lost');
  await settle(token, 'LOSS-TWO', 1000, 'lost');
  await settle(token, 'LOSS-THREE', 1000, 'lost');
  const r = await call('/api/dashboard/guardrails',
    { method: 'POST', token, body: { plannedStakeNaira: 5000 } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.ok, true);
  assert.equal(r.body.source, 'ledger');
  assert.equal(r.body.todayLossNaira, 3000);
  assert.equal(r.body.losingRun, 3);
  assert.equal(r.body.guardrail.dailyLossLimitNaira, 2500);
  assert.equal(r.body.guardrail.limitHit, true);
  assert.equal(r.body.stakePaused, true);
  assert.equal(r.body.suggestedStakeNaira, 0);
  assert.equal(r.body.tilt.level, 'tilt-warning');
  assert.match(r.body.label, /self-reported/i);
  assert.doesNotMatch(JSON.stringify(r.body), /supplied for today|run of 3 supplied/i);
});

test('BG01/BG06: another user ledger never leaks in', async () => {
  const calm = await register();
  await saveLimits(calm);
  await settle(calm, 'WIN-ONE', 500, 'won');
  await settle(calm, 'WIN-TWO', 500, 'won');
  await settle(calm, 'WIN-THREE', 500, 'won');
  const r = await call('/api/dashboard/guardrails',
    { method: 'POST', token: calm, body: { plannedStakeNaira: 500 } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.todayLossNaira, 0);
  assert.equal(r.body.losingRun, 0);
  assert.equal(r.body.stakePaused, false);
  assert.equal(r.body.suggestedStakeNaira, 500);
  assert.equal(r.body.tilt.level, 'none');
});

test('BG01/BG06: thin history and unset bankroll refuse with honest labels', async () => {
  const thin = await register();
  await saveLimits(thin);
  await settle(thin, 'ONLY-ONE', 500, 'lost');
  const r = await call('/api/dashboard/guardrails',
    { method: 'POST', token: thin, body: {} });
  assert.equal(r.status, 422);
  assert.equal(r.body.ok, false);
  assert.equal(r.body.reason, 'not_enough_history');
  assert.match(r.body.label, /not enough history/i);

  const unset = await register();
  await settle(unset, 'A-ONE', 500, 'won');
  await settle(unset, 'A-TWO', 500, 'won');
  await settle(unset, 'A-THREE', 500, 'lost');
  const r2 = await call('/api/dashboard/guardrails',
    { method: 'POST', token: unset, body: {} });
  assert.equal(r2.status, 422);
  assert.equal(r2.body.reason, 'bankroll_not_set');
});

test('BG01/BG06: auth required, caller-supplied facts and bad limits refuse', async () => {
  assert.equal((await call('/api/dashboard/guardrails',
    { method: 'POST', body: {} })).status, 401);
  const token = await register();
  for (const body of [{ todayLossNaira: 0 }, { losingRun: 0 },
    { bankrollNaira: 999999 }, { recent: [] }, { plannedStakeNaira: 0 }]) {
    const r = await call('/api/dashboard/guardrails',
      { method: 'POST', token, body });
    assert.equal(r.status, 422, JSON.stringify(body));
  }
  for (const body of [{ guardrailUnitPct: 50 },
    { guardrailDailyLossLimitPct: 0 }, { bankrollNaira: -1 }]) {
    const r = await call('/api/dashboard/settings',
      { method: 'POST', token, body });
    assert.equal(r.status, 422, JSON.stringify(body));
  }
});

test('BG01/BG06: page names the ledger check and the guest check stays labelled supplied', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(html, /ledgerGuardrail/);
  assert.match(html, /your own ledger/i);
  assert.match(app, /\/api\/dashboard\/guardrails/);
  assert.match(html, /Numbers are as supplied by you/);
});
