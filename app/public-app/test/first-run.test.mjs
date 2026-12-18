// Q84 onboarding, Q86 PWA offline and push shape, Q19 Free Trial
// conversion preview, Q31 help surface, Q109 OpenAPI, Q56 bundle
// scan. All against the real server, no vendor, no money.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';
import { checkOpenApi } from '../../scripts/check-openapi.mjs';
import { scanBundle, servedBundle } from '../../scripts/scan-client-bundle.mjs';

let server, base, token;
before(async () => {
  server = createApp();
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const r = await fetch(base + '/api/auth/register', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'first-run@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }),
  });
  token = (await r.json()).token;
  assert.ok(token);
});
after(() => server.close());

const get = async (path, auth = false) => {
  const r = await fetch(base + path, { headers: auth ? { authorization: `Bearer ${token}` } : {} });
  return { status: r.status, type: r.headers.get('content-type'), body: await r.json().catch(() => null) };
};
const post = async (path, body, auth = true) => {
  const r = await fetch(base + path, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(auth ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body),
  });
  return { status: r.status, body: await r.json() };
};

test('Q84 onboarding: anonymous sees the map, signed-in sees real progress', async () => {
  const anon = await get('/api/onboarding');
  assert.equal(anon.status, 200);
  assert.equal(anon.body.steps.length, 7);
  assert.equal(anon.body.progress.done, 0);
  assert.equal(anon.body.current, 'sign-in');
  assert.equal(anon.body.budgetMs.firstValue, 600000);
  assert.ok(anon.body.billingTrust.length >= 4);
  const mine = await get('/api/onboarding', true);
  assert.equal(mine.body.signedIn, true);
  assert.equal(mine.body.tier, 'free-trial');
  const done = mine.body.steps.filter((s) => s.done).map((s) => s.id);
  assert.deepEqual(done, ['sign-in', 'age-consent', 'trial-pick']);
  assert.equal(mine.body.current, 'upgrade');
  for (const s of mine.body.steps) assert.ok(s.href.startsWith('#'), s.id);
});

test('Q86 PWA: manifest, service worker and icon are served installable', async () => {
  const manifest = await get('/manifest.webmanifest');
  assert.equal(manifest.status, 200);
  assert.equal(manifest.body.name, 'Defter');
  assert.equal(manifest.body.display, 'standalone');
  assert.equal(manifest.body.start_url, '/');
  assert.ok(manifest.body.icons.length >= 1);
  const sw = await fetch(base + '/service-worker.js');
  assert.equal(sw.status, 200);
  assert.equal(sw.headers.get('service-worker-allowed'), '/');
  const js = await sw.text();
  // Every API call is network only; the shell is the offline copy.
  assert.match(js, /url\.pathname\.startsWith\('\/api\/'\)/);
  assert.match(js, /addEventListener\('push'/);
  assert.match(js, /notificationclick/);
  const icon = await fetch(base + '/icon.svg');
  assert.equal(icon.status, 200);
  assert.match(icon.headers.get('content-type'), /svg/);
  const page = await (await fetch(base + '/')).text() + await (await fetch(base + '/app.js')).text();
  assert.ok(page.includes('rel="manifest"'));
  assert.ok(page.includes("serviceWorker.register('/service-worker.js')"));
});

test('Q86 push shape: config names the gate, subscribe stores public shape only', async () => {
  const cfg = await get('/api/push/config');
  assert.equal(cfg.body.configured, false);
  assert.equal(cfg.body.vapidPublicKey, null);
  assert.match(cfg.body.gated, /VAPID/);
  const anon = await post('/api/push/subscribe', { subscription: {} }, false);
  assert.equal(anon.status, 401);
  const bad = await post('/api/push/subscribe', {
    subscription: { endpoint: 'http://push.example.com/x', keys: { p256dh: 'a', auth: 'b' } },
  });
  assert.equal(bad.status, 422);
  assert.equal(bad.body.reason, 'endpoint_must_be_https');
  const ok = await post('/api/push/subscribe', {
    subscription: {
      endpoint: 'https://push.example.com/sub/1',
      keys: { p256dh: 'public-key-shape', auth: 'auth-shape' },
      privateKey: 'must-be-dropped',
    },
  });
  assert.equal(ok.status, 200);
  assert.equal(ok.body.subscriptions, 1);
  assert.equal(ok.body.sending, 'gated_until_deploy');
  const del = await fetch(base + '/api/push/subscribe', {
    method: 'DELETE',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
    body: JSON.stringify({ endpoint: 'https://push.example.com/sub/1' }),
  });
  assert.equal((await del.json()).removed, true);
});

test('Q19 trial preview: double opt-in, one preview, no code, replay safe', async () => {
  const legs = [
    { fixtureId: 'f1', market: 'Over/Under', selection: 'Over 2.5' },
    { fixtureId: '', market: 'BTTS', selection: 'Yes' },
  ];
  const early = await post('/api/trial/conversion-preview', { legs, idempotencyKey: 'k1' });
  assert.equal(early.status, 422);
  assert.equal(early.body.status, 'opt-in-required');
  assert.equal(early.body.code, null);
  const opt = await post('/api/trial/preview/opt-in', {});
  assert.equal(opt.body.status, 'opt-in-pending');
  const wrong = await post('/api/trial/preview/confirm', { token: 'nope' });
  assert.equal(wrong.status, 422);
  const conf = await post('/api/trial/preview/confirm', { token: opt.body.token });
  assert.equal(conf.body.status, 'opted-in');
  const run = await post('/api/trial/conversion-preview', { legs, idempotencyKey: 'k1' });
  assert.equal(run.status, 200);
  assert.equal(run.body.status, 'preview');
  assert.equal(run.body.code, null);
  assert.equal(run.body.quotaCharged, 0);
  assert.equal(run.body.legs[0].ok, true);
  assert.equal(run.body.legs[0].targetMarket, 'Over/Under');
  assert.equal(run.body.legs[1].ok, false);
  const replay = await post('/api/trial/conversion-preview', { legs, idempotencyKey: 'k1' });
  assert.equal(replay.status, 200);
  assert.deepEqual(replay.body.legs, run.body.legs);
  const second = await post('/api/trial/conversion-preview', { legs, idempotencyKey: 'k2' });
  assert.equal(second.status, 422);
  assert.equal(second.body.status, 'preview-already-used');
  const anon = await post('/api/trial/conversion-preview', { legs, idempotencyKey: 'k3' }, false);
  assert.equal(anon.status, 401);
});

test('Q31 help: articles served and the page carries help plus report form', async () => {
  const help = await get('/api/help');
  assert.equal(help.status, 200);
  assert.ok(help.body.articles.length >= 8);
  assert.ok(help.body.tags.includes('payment'));
  const page = await (await fetch(base + '/')).text() + await (await fetch(base + '/app.js')).text();
  for (const s of ['id="help"', 'Report a problem', 'loadHelp', 'reportProblem']) {
    assert.ok(page.includes(s), s);
  }
  const sent = await post('/api/support/report-problem', { tag: 'payment', summary: 'Paid, no access. Ref local_x' });
  assert.equal(sent.status, 201);
  assert.equal(sent.body.item.status, 'pending');
});

test('Q109 OpenAPI: served document matches server routes both ways', async () => {
  const anonDoc = await get('/api/openapi.json');
  assert.equal(anonDoc.status, 401);
  const doc = await get('/api/openapi.json', true);
  assert.equal(doc.status, 200);
  assert.equal(doc.body.openapi, '3.1.0');
  assert.ok(doc.body.paths['/api/onboarding'].get);
  assert.ok(doc.body.paths['/api/trial/conversion-preview'].post);
  const source = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  const check = checkOpenApi(source);
  assert.deepEqual(check.problems, []);
  assert.ok(check.routeCount >= 90);
  // Drift is caught, not waved through.
  const drifted = checkOpenApi(source + "\nif (path === '/api/undocumented') {}");
  assert.equal(drifted.ok, false);
  assert.match(drifted.problems.join(' '), /undocumented/);
});

test('Q56 bundle scan: served client assets carry no secret or placeholder', () => {
  const clean = scanBundle(servedBundle());
  assert.deepEqual(clean.problems, []);
  // Built at runtime so this source file carries no key shape for
  // the repo secret scan to flag; the bundle scanner still sees it.
  const dirty = scanBundle({ 'index.html': 'key ' + 'sk_' + 'live_' + '1234567890abcdef' });
  assert.equal(dirty.ok, false);
  const placeholder = scanBundle({ 'index.html': 'local-placeholder-webhook-secret' });
  assert.equal(placeholder.ok, false);
});
