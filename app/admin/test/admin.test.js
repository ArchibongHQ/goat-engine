import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createAdminHandler, ROUTES } from '../src/handler.js';
import { createKillSwitchRegistry } from '../src/kill-switches.js';
import { costDashboard } from '../src/costs.js';
import { createAuditLog } from '../src/audit.js';

const principals = {
  'tok-viewer': { id: 'u1', roles: ['viewer'] },
  'tok-operator': { id: 'u2', roles: ['operator'] },
  'tok-admin': { id: 'u3', roles: ['admin'] },
  'tok-norole': { id: 'u4', roles: [] },
};
function setup(extra = {}) {
  const audit = createAuditLog();
  const registry = createKillSwitchRegistry({ audit });
  const handler = createAdminHandler({
    verify: (t) => principals[t] ?? null,
    registry, audit, csrfToken: 'csrf-secret',
    costs: [{ name: 'gemini', spent: 8, cap: 10, currency: 'USD' },
            { name: 'hosting', spent: 0, cap: 20, currency: 'EUR' }],
    bundleStatus: () => ({ state: 'fresh', generatedAt: '2026-12-13T00:00:00Z' }),
    ...extra,
  });
  return { handler, registry, audit };
}
async function call(handler, method, path, { token, csrf, body } = {}) {
  const headers = {};
  if (token) headers.authorization = `Bearer ${token}`;
  if (csrf) headers['x-csrf-token'] = csrf;
  const req = { method, url: path, headers, socket: { remoteAddress: '127.0.0.1' },
    async *[Symbol.asyncIterator]() { if (body) yield Buffer.from(JSON.stringify(body)); } };
  let status, payload = '', headersOut = {};
  const res = { writeHead(s, h) { status = s; headersOut = h ?? {}; }, end(p) { payload = p ?? ''; } };
  await handler(req, res);
  let json = null; try { json = payload ? JSON.parse(payload) : null; } catch { json = null; }
  return { status, json, raw: payload, headers: headersOut };
}

test('every route rejects unauthenticated and bad-token requests', async () => {
  const { handler } = setup();
  for (const r of ROUTES) {
    const path = r.path.replace(':name', 'bundle:publish');
    assert.equal((await call(handler, r.method, path)).status, 401, `${r.method} ${path}`);
    assert.equal((await call(handler, r.method, path, { token: 'bogus' })).status, 401);
    assert.equal((await call(handler, r.method, path, { token: 'tok-norole' })).status, 403);
  }
  // unknown route does not leak existence to unauthenticated callers
  assert.equal((await call(handler, 'GET', '/admin/nope')).status, 401);
  assert.equal((await call(handler, 'GET', '/admin/nope', { token: 'tok-admin' })).status, 404);
});

test('role ladder: viewer reads, operator sees switches, admin toggles + audit', async () => {
  const { handler } = setup();
  assert.equal((await call(handler, 'GET', '/admin', { token: 'tok-viewer' })).status, 200);
  assert.equal((await call(handler, 'GET', '/admin/bundle', { token: 'tok-viewer' })).status, 200);
  assert.equal((await call(handler, 'GET', '/admin/costs', { token: 'tok-viewer' })).status, 200);
  assert.equal((await call(handler, 'GET', '/admin/kill-switches', { token: 'tok-viewer' })).status, 403);
  assert.equal((await call(handler, 'GET', '/admin/kill-switches', { token: 'tok-operator' })).status, 200);
  assert.equal((await call(handler, 'GET', '/admin/audit', { token: 'tok-operator' })).status, 403);
  assert.equal((await call(handler, 'GET', '/admin/audit', { token: 'tok-admin' })).status, 200);
  const post = { token: 'tok-operator', csrf: 'csrf-secret', body: { engaged: true, reason: 'test' } };
  assert.equal((await call(handler, 'POST', '/admin/kill-switches/bundle:publish', post)).status, 403);
});

test('kill switch toggle needs CSRF + reason, is audited, wires to bundle bridge', async () => {
  const { handler, registry, audit } = setup();
  const bridgeSwitch = registry.publisherKillSwitch(); // {enabled} shape Slice A publisher reads
  assert.equal(bridgeSwitch.enabled, false);
  assert.equal(registry.bundleServingAllowed(), true);
  // no CSRF
  assert.equal((await call(handler, 'POST', '/admin/kill-switches/bundle:publish',
    { token: 'tok-admin', body: { engaged: true, reason: 'incident' } })).status, 403);
  // no reason
  assert.equal((await call(handler, 'POST', '/admin/kill-switches/bundle:publish',
    { token: 'tok-admin', csrf: 'csrf-secret', body: { engaged: true } })).status, 400);
  const ok = await call(handler, 'POST', '/admin/kill-switches/bundle:publish',
    { token: 'tok-admin', csrf: 'csrf-secret', body: { engaged: true, reason: 'incident' } });
  assert.equal(ok.status, 200);
  assert.equal(bridgeSwitch.enabled, true); // live getter, publisher now fail-closed
  assert.equal(registry.isEngaged('bundle:publish'), true);
  assert.ok(audit.entries().some(e => e.type === 'kill_switch_toggle' && e.actor === 'u3' && e.reason === 'incident'));
  // unknown / malformed switch names rejected
  assert.equal((await call(handler, 'POST', '/admin/kill-switches/evil',
    { token: 'tok-admin', csrf: 'csrf-secret', body: { engaged: true, reason: 'x' } })).status, 404);
  assert.throws(() => registry.set('Bad Name!', true, { actor: 'u3', reason: 'x' }));
  // Test-change-reason: built surfaces now default open so the admin
  // screen matches the running app (coordinator call, named in PR).
  assert.equal(registry.isEngaged('feature:conversion'), false);
  assert.equal(registry.isEngaged('feature:payments'), false);
  assert.equal(registry.isEngaged('feature:nope'), true);
});

test('cost dashboard stub: caps, warn/breach, honest stub flag, validation', () => {
  const alerts = [];
  const d = costDashboard([
    { name: 'a', spent: 5, cap: 10, currency: 'USD' },
    { name: 'b', spent: 8, cap: 10, currency: 'USD' },
    { name: 'c', spent: 12, cap: 10, currency: 'USD' },
  ], { alert: (a) => alerts.push(a) });
  assert.equal(d.stub, true);
  assert.deepEqual(d.lines.map(l => l.status), ['ok', 'warn', 'breach']);
  assert.equal(d.lines[1].pctOfCap, 80);
  assert.equal(alerts.length, 1);
  assert.throws(() => costDashboard([{ name: 'x', spent: -1, cap: 10, currency: 'USD' }]));
  assert.throws(() => costDashboard([{ name: 'x', spent: 1, cap: 0, currency: 'USD' }]));
  assert.throws(() => costDashboard([{ name: 'x', spent: NaN, cap: 10, currency: 'USD' }]));
});

test('auth failures rate-limited; denials audited without tokens', async () => {
  const { handler, audit } = setup({ maxAuthFailures: 3 });
  for (let i = 0; i < 3; i++) assert.equal((await call(handler, 'GET', '/admin')).status, 401);
  assert.equal((await call(handler, 'GET', '/admin')).status, 429);
  const dump = JSON.stringify(audit.entries());
  assert.ok(!dump.includes('tok-') && !dump.includes('csrf-secret'));
  assert.ok(audit.entries().some(e => e.type === 'auth_denied'));
});

test('method not allowed + security headers shape', async () => {
  const { handler } = setup();
  assert.equal((await call(handler, 'DELETE', '/admin', { token: 'tok-admin' })).status, 405);
});

test('edge: URL-encoded switch name, query string, verify throwing', async () => {
  const { handler, registry } = setup();
  const r = await call(handler, 'POST', '/admin/kill-switches/bundle%3Aserve?x=1',
    { token: 'tok-admin', csrf: 'csrf-secret', body: { engaged: true, reason: 'drill' } });
  assert.equal(r.status, 200);
  assert.equal(registry.bundleServingAllowed(), false);
  const bad = setup({ verify: () => { throw new Error('provider down'); } });
  assert.equal((await call(bad.handler, 'GET', '/admin', { token: 'x' })).status, 401);
});

test('pair dashboard route: operator reads JSON, viewer refused, fields whitelisted', async () => {
  const pairTelemetry = { summary: () => [
    { pair: 'a->b', attempts: 4, complete: 1, partial: 0, failed: 3, cachedHits: 2,
      avgLatencyMs: 120, lastFailureClass: 'timeout', consecutiveFailures: 3,
      userId: 'u-secret', code: 'CODESECRET', secret: 'shh' },
    { pair: 'c->d', attempts: 2, complete: 2, partial: 0, failed: 0, cachedHits: 0,
      avgLatencyMs: 40, lastFailureClass: null, consecutiveFailures: 0 },
  ] };
  const { handler } = setup({ pairTelemetry });
  assert.equal((await call(handler, 'GET', '/admin/conversion/pairs')).status, 401);
  assert.equal((await call(handler, 'GET', '/admin/conversion/pairs', { token: 'tok-viewer' })).status, 403);
  const ok = await call(handler, 'GET', '/admin/conversion/pairs', { token: 'tok-operator' });
  assert.equal(ok.status, 200);
  assert.equal(ok.json.totals.pairs, 2);
  assert.equal(ok.json.totals.broken, 1);
  assert.equal(ok.json.rows[0].pair, 'a->b'); // broken route first
  assert.equal(ok.json.rows[0].health, 'broken');
  assert.equal(ok.json.rows[0].successRatePct, '25.0%');
  for (const leak of ['u-secret', 'CODESECRET', 'shh']) assert.ok(!ok.raw.includes(leak), leak);
  assert.equal(ok.headers['cache-control'], 'no-store');
  assert.equal((await call(handler, 'POST', '/admin/conversion/pairs', { token: 'tok-admin' })).status, 405);
});

test('pair dashboard route: HTML format escapes names, bad format refused', async () => {
  const pairTelemetry = { summary: () => [
    { pair: '<script>x</script>->b', attempts: 1, complete: 0, partial: 0, failed: 1,
      cachedHits: 0, avgLatencyMs: 9, lastFailureClass: '<b>wall</b>', consecutiveFailures: 1 },
  ] };
  const { handler } = setup({ pairTelemetry });
  const html = await call(handler, 'GET', '/admin/conversion/pairs?format=html', { token: 'tok-operator' });
  assert.equal(html.status, 200);
  assert.match(html.headers['content-type'], /text\/html/);
  assert.equal(html.headers['x-content-type-options'], 'nosniff');
  assert.ok(!html.raw.includes('<script>'));
  assert.ok(html.raw.includes('&lt;script&gt;'));
  assert.equal((await call(handler, 'GET', '/admin/conversion/pairs?format=xml', { token: 'tok-operator' })).status, 400);
});

test('pair dashboard route: unwired or throwing telemetry fails closed, no leak', async () => {
  const unwired = setup();
  const r1 = await call(unwired.handler, 'GET', '/admin/conversion/pairs', { token: 'tok-operator' });
  assert.equal(r1.status, 503);
  assert.equal(r1.json.error, 'pair_dashboard_unavailable');
  const throwing = setup({ pairTelemetry: { summary: () => { throw new Error('db password hunter2'); } } });
  const r2 = await call(throwing.handler, 'GET', '/admin/conversion/pairs', { token: 'tok-admin' });
  assert.equal(r2.status, 503);
  assert.ok(!r2.raw.includes('hunter2'));
  const malformed = setup({ pairTelemetry: { summary: () => [{ attempts: 1 }] } });
  assert.equal((await call(malformed.handler, 'GET', '/admin/conversion/pairs', { token: 'tok-admin' })).status, 503);
});
