// Announcements wiring (slice EF, 19 Dec 2026): the operator store
// reaches subscribers on the next request, with fallback, expiry,
// targeting and fail-safe rules from DT-ANNOUNCEMENTS-2026-12-19.
// Localhost proof only, stays BUILT under the strict DONE rule.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const rec = (over = {}) => ({
  id: 'ann-1', title: 'Real announcement', body: 'Operator words.',
  publishedAt: '2026-12-19T08:00:00.000Z', expiresAt: null,
  audience: 'all', createdBy: 'local-admin', expiredAt: null, ...over,
});

async function start(records) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-ann-'));
  const path = join(dir, 'announcements.json');
  if (records === 'corrupt') writeFileSync(path, '{not json');
  else if (records) writeFileSync(path, JSON.stringify({ version: 1, announcements: records }));
  const server = createApp({ env: { GOAT_ANNOUNCEMENTS_PATH: path } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (p, { method = 'GET', token, body, headers = {} } = {}) => {
    const r = await fetch(base + p, {
      method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  let seq = 0;
  const register = async () => {
    seq += 1;
    const r = await call('/api/auth/register', { method: 'POST',
      body: { email: `ann${seq}@example.com`, password: 'password123',
        ageDeclared18: true, legalVersion: '2026-12-draft' } });
    assert.equal(r.status, 201, JSON.stringify(r.body));
    return r.body.token;
  };
  const pay = async (token) => {
    const co = await call('/api/payments/checkout', { method: 'POST', token,
      body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
    assert.equal(co.status, 201, JSON.stringify(co.body));
    const sim = await call('/api/payments/simulate-success', { method: 'POST',
      body: { reference: co.body.checkout.reference } });
    assert.equal(sim.status, 200, JSON.stringify(sim.body));
  };
  const titles = async (opts) => {
    const r = await call('/api/community/announcements', opts);
    assert.equal(r.status, 200, JSON.stringify(r.body));
    return r.body.announcements.map((a) => a.title);
  };
  return { server, base, call, register, pay, titles, close: () => server.close() };
}

test('missing store serves the frozen list, POST still 405, no invented winners', async () => {
  const app = await start(null);
  try {
    const r = await app.call('/api/community/announcements');
    assert.equal(r.status, 200);
    assert.equal(r.body.readOnly, true);
    assert.ok(r.body.announcements.length >= 1);
    assert.doesNotMatch(JSON.stringify(r.body), /winner|won|profit/i);
    const post = await app.call('/api/community/announcements',
      { method: 'POST', body: {} });
    assert.equal(post.status, 405);
  } finally { app.close(); }
});

test('first real publish replaces the fallback whole, newest first, public shape only', async () => {
  const app = await start([
    rec({ id: 'ann-old', title: 'Older', publishedAt: '2026-12-18T08:00:00.000Z' }),
    rec({ id: 'ann-new', title: 'Newer', publishedAt: '2026-12-19T09:00:00.000Z' }),
  ]);
  try {
    const r = await app.call('/api/community/announcements');
    assert.deepEqual(r.body.announcements.map((a) => a.title), ['Newer', 'Older']);
    assert.doesNotMatch(JSON.stringify(r.body), /Local beta build/);
    for (const item of r.body.announcements) {
      assert.deepEqual(Object.keys(item).sort(), ['body', 'date', 'id', 'title']);
    }
    assert.equal(r.body.announcements[0].date, '2026-12-19');
  } finally { app.close(); }
});

test('expired and early-expired records are absent; all-expired serves empty, not fallback', async () => {
  const app = await start([
    rec({ id: 'ann-live', title: 'Live one' }),
    rec({ id: 'ann-past', title: 'Past expiry', expiresAt: '2020-01-01T00:00:00.000Z' }),
    rec({ id: 'ann-early', title: 'Early expired', expiredAt: '2026-12-19T09:00:00.000Z' }),
  ]);
  try {
    assert.deepEqual(await app.titles(), ['Live one']);
  } finally { app.close(); }
  const app2 = await start([
    rec({ id: 'ann-past', title: 'Past expiry', expiresAt: '2020-01-01T00:00:00.000Z' }),
  ]);
  try {
    assert.deepEqual(await app2.titles(), []);
  } finally { app2.close(); }
});

test('corrupt store serves empty with 200 and the page shows the plain note', async () => {
  const app = await start('corrupt');
  try {
    const r = await app.call('/api/community/announcements');
    assert.equal(r.status, 200);
    assert.deepEqual(r.body, { announcements: [], readOnly: true });
    const page = await (await fetch(app.base + '/community')).text();
    assert.match(page, /No announcements/);
    assert.doesNotMatch(page, /Local beta build/);
  } finally { app.close(); }
});

test('guest sees audience all only; invalid token reads as guest', async () => {
  const app = await start([
    rec({ id: 'ann-all', title: 'For all' }),
    rec({ id: 'ann-founding', title: 'Founding only', audience: 'founding' }),
    rec({ id: 'ann-tier', title: 'Tier only', audience: 'tier:odogwu' }),
  ]);
  try {
    assert.deepEqual(await app.titles(), ['For all']);
    assert.deepEqual(await app.titles({ token: 'not-a-real-token' }), ['For all']);
  } finally { app.close(); }
});

test('founding item needs a paid assigned member and the read assigns nobody', async () => {
  const app = await start([
    rec({ id: 'ann-all', title: 'For all' }),
    rec({ id: 'ann-founding', title: 'Founding only', audience: 'founding' }),
  ]);
  try {
    const member = await app.register();
    await app.pay(member);
    // Assignment happens when the first paid pass starts, in paid
    // order, so the founding item is present without any read
    // assigning it first.
    assert.ok((await app.titles({ token: member })).includes('Founding only'));
    const assigned = await app.call('/api/founding', { token: member });
    assert.equal(assigned.body.founding, true);
    const other = await app.register();
    assert.deepEqual(await app.titles({ token: other }), ['For all']);
    const unassigned = await app.call('/api/founding', { token: other });
    assert.equal(unassigned.body.founding, false,
      'a pure read assigns nobody who has not paid');
  } finally { app.close(); }
});

test('tier item matches live entitlement only; forged tier claims change nothing', async () => {
  const app = await start([
    rec({ id: 'ann-all', title: 'For all' }),
    rec({ id: 'ann-odo', title: 'Odogwu only', audience: 'tier:odogwu' }),
    rec({ id: 'ann-jjc', title: 'Jjc only', audience: 'tier:jjc' }),
  ]);
  try {
    const token = await app.register();
    await app.pay(token);
    const mine = await app.titles({ token });
    assert.ok(mine.includes('Odogwu only'));
    assert.ok(!mine.includes('Jjc only'));
    const forged = await app.call('/api/community/announcements?tier=odogwu',
      { headers: { 'x-tier': 'odogwu' } });
    assert.deepEqual(forged.body.announcements.map((a) => a.title), ['For all']);
  } finally { app.close(); }
});

test('operator HTML in title and body renders escaped on /community', async () => {
  const app = await start([
    rec({ title: '<script>alert(1)</script>', body: '<b>bold</b> & "quoted"' }),
  ]);
  try {
    const page = await (await fetch(app.base + '/community')).text();
    assert.doesNotMatch(page, /<script>alert/);
    assert.match(page, /&lt;script&gt;/);
    assert.match(page, /&lt;b&gt;bold&lt;\/b&gt;/);
  } finally { app.close(); }
});
