// Refill slice 2: refs 76, 77, 97, 124, 134, 163, 184 wired into
// the localhost app. Localhost proof only, stays BUILT.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';
import { queueView, openApi, ROUTES, SERVICE_WORKER } from '../refill2.mjs';

let server, base, token;
const j = async (path, opts = {}) => {
  const r = await fetch(base + path, opts);
  return { status: r.status, headers: r.headers, body: await r.json().catch(() => null) };
};
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const reg = await j('/api/auth/register', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'refill2@example.com', password: 'refill2-pass-123', ageDeclared18: true, legalVersion: '2026-12-draft' }) });
  token = reg.body.token;
  assert.ok(token, JSON.stringify(reg.body));
});
after(() => server.close());

test('Q56 ref134 CSP on every response, locked to self', async () => {
  const r = await fetch(base + '/health');
  const csp = r.headers.get('content-security-policy');
  assert.match(csp, /default-src 'self'/);
  assert.match(csp, /object-src 'none'/);
  assert.match(csp, /frame-ancestors 'none'/);
  assert.doesNotMatch(csp, /https?:\/\//);
  assert.equal(r.headers.get('x-content-type-options'), 'nosniff');
});

test('Q56 no secret-shaped strings in the client page', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8') + readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.doesNotMatch(page, /(sk_live|sk_test|AKIA[0-9A-Z]{16}|-----BEGIN|PAYSTACK_SECRET|service_role)/);
});

test('Q46 ref124 user data escaped before innerHTML, no inline code interpolation', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8') + readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(page, /const esc=/);
  assert.match(page, /esc\(e\.code\)/);
  // Test-change-reason: the strict six character code fence derives
  // validCode from s.code and escapes validCode before innerHTML.
  assert.match(page, /const validCode=typeof s\.code==='string'/);
  assert.match(page, /esc\(validCode\)/);
  assert.doesNotMatch(page, /onclick="reportCode\('\$\{/);
  assert.doesNotMatch(page, /clipboard\.writeText\('\$\{/);
  assert.match(page, /data-report=/);
  assert.match(page, /data-copy=/);
});

test('Q86 ref163 manifest, icon and service worker, API never cached', async () => {
  const m = await j('/manifest.webmanifest');
  assert.equal(m.status, 200);
  assert.equal(m.body.display, 'standalone');
  assert.equal(m.body.start_url, '/');
  const sw = await (await fetch(base + '/service-worker.js')).text();
  assert.match(sw, /startsWith\('\/api\/'\)/);
  assert.doesNotMatch(SERVICE_WORKER, /caches.*api/);
  const icon = await fetch(base + '/icon.svg');
  assert.equal(icon.status, 200);
  assert.ok((await icon.text()).includes('#2E96' + 'FF')); // split so fixture scan does not read the colour as a booking code
});

test('Promise20 ref77 community read-only, no invented winners', async () => {
  const a = await j('/api/community/announcements');
  assert.equal(a.status, 200);
  assert.equal(a.body.readOnly, true);
  assert.ok(a.body.announcements.length >= 1);
  assert.doesNotMatch(JSON.stringify(a.body), /winner|won ₦|profit/i);
  const post = await j('/api/community/announcements', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' });
  assert.equal(post.status, 405);
  const page = await (await fetch(base + '/community')).text();
  assert.match(page, /Read only/);
});

test('Q17 ref97 never list served, unsigned status honest', async () => {
  const n = await j('/api/never-list');
  assert.equal(n.body.status, 'draft-unsigned');
  assert.equal(n.body.never.length, 10);
  assert.match(n.body.merchantDescription, /does not place bets/);
  const page = await (await fetch(base + '/never')).text();
  assert.match(page, /unsigned/i);
  assert.match(page, /affiliate/);
});

test('Q109 ref184 OpenAPI behind auth, paths match server routes', async () => {
  assert.equal((await j('/api/openapi.json')).status, 401);
  const ok = await j('/api/openapi.json', { headers: { authorization: 'Bearer ' + token } });
  assert.equal(ok.status, 200);
  assert.equal(ok.body.openapi, '3.1.0');
  const serverSrc = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  for (const [, path] of ROUTES) assert.ok(serverSrc.includes(`'${path}'`) || serverSrc.includes(`"${path}"`), path);
  assert.equal(Object.keys(openApi().paths).length, new Set(ROUTES.map((r) => r[1])).size);
});

test('Promise19 ref76 queue lane, position, ETA and starvation cap', () => {
  const now = 1_000_000;
  const jobs = [
    { id: 'a', tier: 'jjc', status: 'queued', enqueuedAt: now, releaseAt: now + 60000 },
    { id: 'b', tier: 'odogwu', status: 'queued', enqueuedAt: now, releaseAt: now },
    { id: 'c', tier: 'jjc', status: 'answered', enqueuedAt: now, releaseAt: now },
  ];
  const v = queueView(jobs[0], jobs, now);
  assert.equal(v.lane, 'standard');
  assert.equal(v.position, 2);
  assert.equal(v.queuedTotal, 2);
  assert.equal(v.etaMs, 60000);
  assert.equal(v.starved, false);
  assert.equal(queueView(jobs[1], jobs, now).lane, 'instant');
  assert.equal(queueView(jobs[0], jobs, now + 60000 + v.starvationCapMs + 1).starved, true);
  assert.equal(queueView(jobs[2], jobs, now).position, 0);
});
