// Refill after PR #579: Q56 CSP and no secrets in client, Q46 safe
// rendering of user data in the page, Q47 method and extra-field
// hardening. Localhost only, no vendor call, no money.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('Q56 every response carries CSP and the security header set', async () => {
  for (const path of ['/', '/health', '/no-such-route']) {
    const r = await fetch(base + path);
    await r.text();
    const csp = r.headers.get('content-security-policy') || '';
    for (const d of ["default-src 'self'", "object-src 'none'", "base-uri 'self'",
      "frame-ancestors 'none'", "form-action 'self'", "connect-src 'self'"])
      assert.ok(csp.includes(d), `${path} CSP missing ${d}: ${csp}`);
    assert.ok(!csp.includes('*'), `${path} CSP must not wildcard: ${csp}`);
    assert.equal(r.headers.get('x-content-type-options'), 'nosniff');
    assert.equal(r.headers.get('x-frame-options'), 'DENY');
    assert.ok(r.headers.get('referrer-policy'));
    assert.ok(r.headers.get('permissions-policy'));
    // HSTS stays production only: localhost is plain HTTP.
    assert.equal(r.headers.get('strict-transport-security'), null);
  }
});

test('Q56 CSP has no unsafe-inline and the page carries no inline code', async () => {
  for (const path of ['/', '/health', '/app.js', '/app.css']) {
    const r = await fetch(base + path);
    await r.text();
    const csp = r.headers.get('content-security-policy') || '';
    assert.ok(!csp.includes('unsafe-inline'), `${path} CSP allows unsafe-inline: ${csp}`);
    assert.ok(csp.includes("script-src 'self'"), `${path} script-src: ${csp}`);
    assert.ok(csp.includes("style-src 'self'"), `${path} style-src: ${csp}`);
  }
  const page = await (await fetch(base + '/')).text();
  assert.ok(!page.includes('onclick='), 'inline handler left in page');
  assert.ok(!page.includes('<style'), 'inline style block left in page');
  assert.ok(!/ style="/.test(page), 'style attribute left in page');
  assert.match(page, /<script src="\/app\.js" defer><\/script>/);
  assert.match(page, /<link rel="stylesheet" href="\/app\.css">/);
  const js = await fetch(base + '/app.js');
  assert.equal(js.status, 200);
  assert.match(js.headers.get('content-type'), /javascript/);
  assert.match(await js.text(), /data-action/);
  const css = await fetch(base + '/app.css');
  assert.equal(css.status, 200);
  assert.match(css.headers.get('content-type'), /text\/css/);
  await css.text();
});

test('Q56 client page carries no secret-shaped strings', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8') + readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  for (const re of [/sk_(live|test)_/, /AKIA[0-9A-Z]{16}/, /-----BEGIN [A-Z ]*PRIVATE KEY/,
    /xox[baprs]-/, /ghp_[A-Za-z0-9]{20,}/, /AIza[0-9A-Za-z_-]{20,}/])
    assert.ok(!re.test(page), `secret shape in client: ${re}`);
});

test('Q46 user data is escaped before innerHTML, never interpolated into handlers', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8') + readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(page, /const esc=/, 'escape helper present');
  // Code Hub entries and dashboard slips are user or board data.
  assert.match(page, /esc\(e\.bookmaker\)/);
  assert.match(page, /esc\(e\.code\)/);
  // Test-change-reason: the strict six character code fence derives
  // validCode from s.code and escapes validCode before innerHTML.
  assert.match(page, /const validCode=typeof s\.code==='string'/);
  assert.match(page, /esc\(validCode\)/);
  assert.ok(!page.includes("reportCode('${"), 'no id interpolated into onclick');
  assert.ok(!page.includes("writeText('${"), 'no code interpolated into onclick');
  assert.match(page, /data-report=/);
  assert.match(page, /data-copy=/);
});

test('Q47 wrong methods and unknown routes fail closed, extra fields grant nothing', async () => {
  const post = (path, body, headers = {}) => fetch(base + path, {
    method: 'POST', headers: { 'content-type': 'application/json', ...headers },
    body: JSON.stringify(body),
  });
  // Write routes do not answer reads, read routes do not accept writes
  // that change state, unknown API paths are 404 with no detail leak.
  assert.equal((await fetch(base + '/api/auth/register')).status, 404);
  assert.equal((await fetch(base + '/api/payments/checkout')).status, 404);
  const unknown = await fetch(base + '/api/admin/users');
  assert.equal(unknown.status, 404);
  assert.deepEqual(await unknown.json(), { error: 'not_found' });
  // Extra privileged fields are rejected outright, no account made.
  const bad = await post('/api/auth/register', {
    email: 'refill3@example.com', password: 'password123', ageDeclared18: true,
    legalVersion: '2026-12-draft', tier: 'odogwu', role: 'admin', entitled: true,
  });
  assert.equal(bad.status, 422);
  assert.equal((await bad.json()).error, 'unknown_fields');
  const reg = await post('/api/auth/register', {
    email: 'refill3@example.com', password: 'password123', ageDeclared18: true,
    legalVersion: '2026-12-draft',
  });
  const body = await reg.json();
  assert.equal(reg.status, 201, JSON.stringify(body));
  // Same fence on checkout: a smuggled amount or entitlement field
  // is rejected before any checkout exists.
  const co = await post('/api/payments/checkout',
    { tier: 'jjc', days: 1, amountMinor: 1, entitled: true },
    { authorization: `Bearer ${body.token}` });
  assert.equal(co.status, 422);
  assert.equal((await co.json()).error, 'unknown_fields');
  const me = await (await fetch(base + '/api/auth/me', {
    headers: { authorization: `Bearer ${body.token}` },
  })).json();
  assert.notEqual(me.user?.role, 'admin');
  const ent = await (await fetch(base + '/api/payments/entitlement', {
    headers: { authorization: `Bearer ${body.token}` },
  })).json();
  assert.ok(!ent.entitlement || ent.entitlement.tier !== 'odogwu',
    `extra fields must not grant odogwu: ${JSON.stringify(ent)}`);
});
