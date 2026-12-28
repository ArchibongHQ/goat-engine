// Clerk page wiring: the account page can start a real Clerk
// sign-in (Google, Apple, Facebook, X, phone, username; password
// and email code off) and exchange the session token at
// /api/auth/clerk-session. Unconfigured fails closed: buttons off,
// no Clerk script, missing env names only. No real key anywhere:
// the fixture publishable key encodes clerk.example.com.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';
import { clerkPageConfig, CLERK_STRATEGIES } from '../clerk-page.mjs';
import { LEGAL_VERSION } from '../local-services.mjs';

const FAKE_PK = 'pk_test_' + Buffer.from('clerk.example.com$').toString('base64');
const configuredEnv = { NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: FAKE_PK,
  CLERK_AUTHORIZED_PARTIES: 'http://127.0.0.1:8788' };

async function withServer(env, fn) {
  const server = createApp({ env });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { await fn(base); } finally { server.close(); }
}

test('unconfigured: config fails closed, names only, CSP locked to self', async () => {
  await withServer({}, async (base) => {
    const r = await fetch(base + '/api/auth/clerk-config');
    const body = await r.json();
    assert.equal(r.status, 200);
    assert.equal(body.configured, false);
    assert.equal(body.publishableKey, null);
    assert.equal(body.frontendApi, null);
    assert.deepEqual(body.missing,
      ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_AUTHORIZED_PARTIES']);
    assert.equal(body.legalVersion, LEGAL_VERSION);
    const csp = r.headers.get('content-security-policy');
    assert.ok(!csp.includes('https://'), csp);
    assert.ok(!csp.includes('unsafe-inline'), csp);
  });
});

test('configured: publishable key and exact host served, CSP widened to that host only', async () => {
  await withServer(configuredEnv, async (base) => {
    const r = await fetch(base + '/api/auth/clerk-config');
    const body = await r.json();
    assert.equal(body.configured, true);
    assert.equal(body.publishableKey, FAKE_PK);
    assert.equal(body.frontendApi, 'clerk.example.com');
    assert.deepEqual(body.strategies, [...CLERK_STRATEGIES]);
    assert.equal(body.passwordAndEmailCode, 'off');
    const csp = r.headers.get('content-security-policy');
    assert.ok(csp.includes("script-src 'self' https://clerk.example.com"), csp);
    assert.ok(csp.includes("connect-src 'self' https://clerk.example.com"), csp);
    assert.ok(!csp.includes('*'), csp);
    assert.ok(!csp.includes('unsafe-inline'), csp);
    assert.ok(!csp.includes('unsafe-eval'), csp);
  });
});

test('secret-shaped or partial config is never served to the page', () => {
  const secret = clerkPageConfig({
    NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'sk_' + 'test_fixture-not-real',
    CLERK_AUTHORIZED_PARTIES: 'http://127.0.0.1:8788' });
  assert.equal(secret.configured, false);
  assert.equal(secret.publishableKey, null);
  assert.ok(!JSON.stringify(secret).includes('fixture-not-real'));
  const partial = clerkPageConfig({ NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: FAKE_PK });
  assert.equal(partial.configured, false);
  assert.equal(partial.publishableKey, null);
  assert.deepEqual(partial.missing, ['CLERK_AUTHORIZED_PARTIES']);
});

test('page carries social phone username buttons, disabled until configured', async () => {
  await withServer({}, async (base) => {
    const page = await (await fetch(base + '/')).text();
    for (const strategy of ['oauth_google', 'oauth_apple', 'oauth_facebook', 'oauth_x'])
      assert.ok(page.includes(`data-arg="${strategy}" disabled`), strategy);
    for (const id of ['clerkLegal', 'clerkPhone', 'clerkUsername', 'clerkCode', 'clerkOut'])
      assert.ok(page.includes(`id="${id}"`), id);
    assert.match(page, /Password and email codes are off/);
    assert.match(page, /I am 18 or older/);
  });
});

test('app script exchanges the Clerk session token and stores the app token', () => {
  const js = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.ok(js.includes("api('/api/auth/clerk-config')"));
  // Test-change-reason: the old assertion required the unpinned
  // @5 tag, which is the defect lane 4456 gap 7 named. ClerkJS is
  // pinned to one exact release, so sign-in cannot change with no
  // diff in this repo. A version bump changes the pin and this
  // assertion together, after the upgrade check in app.js.
  assert.ok(js.includes("const CLERK_JS_VERSION='5.127.2'"));
  assert.ok(js.includes("'/npm/@clerk/clerk-js@'+CLERK_JS_VERSION+'/dist/clerk.browser.js'"));
  assert.ok(!js.includes('@clerk/clerk-js@5/'), 'bare major tag must never return');
  const pin = js.match(/CLERK_JS_VERSION='([^']+)'/);
  assert.match(pin[1], /^\d+\.\d+\.\d+$/, 'pin must be an exact three-part version');
  assert.ok(js.includes('data-clerk-publishable-key') || js.includes('clerkPublishableKey'));
  assert.ok(js.includes('authenticateWithRedirect'));
  assert.ok(js.includes('handleRedirectCallback'));
  assert.ok(js.includes("strategy:'phone_code'") || js.includes('phone_code'));
  assert.ok(js.includes("api('/api/auth/clerk-session'"));
  assert.ok(js.includes('ageDeclared18:true'));
  assert.ok(js.includes("localStorage.setItem('goatToken',token)"));
  // Password and email code factors are never started from this page.
  assert.ok(!js.includes("strategy:'email_code'"));
  assert.ok(!js.includes("strategy:'password'"));
  assert.ok(!js.includes('mountSignIn'));
});
