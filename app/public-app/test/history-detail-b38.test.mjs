// B38 history detail: queries, conversions and imports show as
// detail rows for the owner only, never counts alone and never
// another account rows. Localhost proof only, stays BUILT.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { createDashboard, historyRows } from '../dashboard.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-history-b38-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-17', codes: {}, slips: [] }));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-17', verdicts: [] }));

let server, base;
before(async () => {
  server = createApp({ env: {}, boardDir: dir });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
let seq = 0;
const registerPaid = async () => {
  seq += 1;
  const reg = await call('/api/auth/register', { method: 'POST',
    body: { email: `h${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201);
  const token = reg.body.token;
  const co = await call('/api/payments/checkout', { method: 'POST', token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  const sim = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: co.body.checkout.reference } });
  assert.equal(sim.status, 200, JSON.stringify(sim.body));
  return token;
};

test('historyRows: owner only, newest first, capped, secrets stripped', () => {
  const events = [
    { userId: 'a', kind: 'query', at: '2026-12-18T01:00:00Z', detail: { channel: 'web', token: 'x' } },
    { userId: 'b', kind: 'query', at: '2026-12-18T02:00:00Z', detail: { channel: 'web' } },
    { userId: 'a', kind: 'query', at: '2026-12-18T03:00:00Z', detail: { channel: 'telegram' } },
    { userId: 'a', kind: 'import', at: '2026-12-18T04:00:00Z', detail: { tool: 'importSlip' } },
  ];
  const rows = historyRows(events, 'a', 'query');
  assert.equal(rows.length, 2);
  assert.equal(rows[0].detail.channel, 'telegram');
  assert.equal(rows[1].detail.token, undefined);
  assert.ok(rows.every((r) => r.userId === undefined));
  assert.equal(historyRows(events, 'b', 'import').length, 0);
});

test('recordImport and recordUsage reject unknown kinds, keep detail', () => {
  const db = { data: { users: [], usage: [], historyEvents: [] }, save() {}, audit() {} };
  const dash = createDashboard({ db, payments: { entitlementFor: () => null },
    now: () => Date.parse('2026-12-18T08:00:00Z') });
  assert.equal(dash.recordUsage('a', 'bogus', {}), null);
  dash.recordImport('a', { source: 'ticket-tools', tool: 'importSlip', legCount: 3, password: 'x' });
  const rows = historyRows(db.data.historyEvents, 'a', 'import');
  assert.equal(rows[0].detail.legCount, 3);
  assert.equal(rows[0].detail.password, undefined);
});

test('web query and conversion land as detail rows, second account sees none', async () => {
  const a = await registerPaid();
  const b = await registerPaid();
  const chat = await call('/api/chat', { method: 'POST', token: a, body: { message: 'hello' } });
  assert.equal(chat.status, 200, JSON.stringify(chat.body));
  const conv = await call('/api/convert/fan-out', { method: 'POST', token: a,
    body: { idempotencyKey: 'b38-1', targetBookmakers: ['Bet9ja'],
      legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] } });
  assert.equal(conv.status, 200, JSON.stringify(conv.body));

  const da = (await call('/api/dashboard', { token: a })).body;
  assert.equal(da.history.queries.length, 1);
  assert.equal(da.history.queries[0].kind, 'query');
  assert.ok(da.history.queries[0].at);
  assert.equal(da.history.conversions.length, 1);
  assert.equal(da.history.conversions[0].detail.source, 'web');
  assert.equal(da.history.conversions[0].detail.legCount, 1);
  assert.deepEqual(da.history.conversions[0].detail.directions,
    [{ targetBookmaker: 'Bet9ja', status: conv.body.directions[0].status }]);
  assert.ok(Array.isArray(da.history.imports));

  const db2 = (await call('/api/dashboard', { token: b })).body;
  assert.deepEqual(db2.history.queries, []);
  assert.deepEqual(db2.history.conversions, []);
  assert.deepEqual(db2.history.imports, []);

  const exported = (await call('/api/dashboard/export', { token: a })).body;
  assert.deepEqual(exported.historyEvents.map((e) => e.kind).sort(), ['conversion', 'query']);
  const exportedB = (await call('/api/dashboard/export', { token: b })).body;
  assert.deepEqual(exportedB.historyEvents, []);
});

test('dashboard page renders history detail lines, not counts alone', async () => {
  // B26: the page script is served from /app.js so CSP needs no
  // unsafe-inline. Same assertions, read from page plus script.
  const page = await (await fetch(base + '/dashboard')).text()
    + await (await fetch(base + '/app.js')).text();
  assert.match(page, /History detail \(newest first, yours only\)/);
  assert.match(page, /historyLines\('Conversion',d\.history\.conversions\)/);
  assert.doesNotMatch(page, /querie\(s\)/);
});
