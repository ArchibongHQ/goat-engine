// Umami consent surface: no event before consent, stored choice,
// decline makes zero network calls, accept sends one event through
// the route only when config is present and wording is approved.
// Wording is still a labelled draft, so the live surface is dormant:
// no tag, no vendor call, nothing published by this slice.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  ANALYTICS_CONSENT_KEY, CONSENT_WORDING, consentBannerHtml,
  consentSurfaceConfig, createAnalyticsConsent, handleAnalyticsEvent,
} from '../analytics-consent.mjs';
import { createApp } from '../server.mjs';

const memStorage = () => {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    dump: () => Object.fromEntries(m),
  };
};
const CONFIGURED = { UMAMI_URL: 'https://gateway.umami.is', UMAMI_WEBSITE_ID: 'site-id-for-test' };

test('wording gap is named: draft, not approved, not live', () => {
  assert.equal(CONSENT_WORDING.approved, false);
  assert.equal(CONSENT_WORDING.draft, true);
  assert.match(CONSENT_WORDING.text, /draft/i);
  assert.match(CONSENT_WORDING.text, /not live/i);
  const html = consentBannerHtml();
  assert.match(html, /data-analytics-consent="accept"/);
  assert.match(html, /data-analytics-consent="decline"/);
  assert.match(html, /draft/i);
  assert.doesNotMatch(html, /umami\.is|script/i);
});

test('no event before consent and decline is zero network, choice stored', async () => {
  const storage = memStorage();
  const sends = [];
  const c = createAnalyticsConsent({
    storage, configured: true, wordingApproved: true,
    sendEvent: async (e) => { sends.push(e); return { tracked: true }; },
  });
  assert.equal(c.choice(), null);
  assert.equal(c.shouldShow(), true);
  const before = await c.track({ name: 'page_view', url: '/' });
  assert.equal(before.tracked, false);
  assert.equal(before.reason, 'consent_required');
  assert.equal(sends.length, 0);
  const declined = c.decline();
  assert.equal(declined.choice, 'declined');
  assert.equal(sends.length, 0);
  assert.equal(storage.dump()[ANALYTICS_CONSENT_KEY], 'declined');
  assert.equal(c.shouldShow(), false);
  const afterDecline = await c.track({ name: 'page_view', url: '/' });
  assert.equal(afterDecline.tracked, false);
  assert.equal(sends.length, 0);
});

test('accept stores choice and sends exactly one event when configured', async () => {
  const storage = memStorage();
  const sends = [];
  const c = createAnalyticsConsent({
    storage, configured: true, wordingApproved: true,
    sendEvent: async (e) => { sends.push(e); return { tracked: true }; },
  });
  const r = await c.accept({ name: 'page_view', url: '/' });
  assert.equal(r.tracked, true);
  assert.equal(storage.dump()[ANALYTICS_CONSENT_KEY], 'accepted');
  assert.deepEqual(sends, [{ name: 'page_view', url: '/', consent: true }]);
  assert.equal(c.shouldShow(), false);
  c.withdraw();
  assert.equal(c.choice(), null);
  const stopped = await c.track({ name: 'page_view', url: '/' });
  assert.equal(stopped.tracked, false);
  assert.equal(sends.length, 1);
});

test('accept with no config or draft wording stores choice, zero sends', async () => {
  for (const opts of [
    { configured: false, wordingApproved: true, reason: 'not_configured' },
    { configured: true, wordingApproved: false, reason: 'wording_not_approved' },
  ]) {
    const storage = memStorage();
    const sends = [];
    const c = createAnalyticsConsent({
      storage, configured: opts.configured, wordingApproved: opts.wordingApproved,
      sendEvent: async (e) => { sends.push(e); return { tracked: true }; },
    });
    assert.equal(c.shouldShow(), false);
    const r = await c.accept({ name: 'page_view', url: '/' });
    assert.equal(r.tracked, false);
    assert.equal(r.reason, opts.reason);
    assert.equal(sends.length, 0);
    assert.equal(storage.dump()[ANALYTICS_CONSENT_KEY], 'accepted');
  }
});

test('route handler: consent, config and wording gates, then one event', async () => {
  const calls = [];
  const track = async (e) => { calls.push(e); return { ok: true, tracked: true }; };
  const base = { env: CONFIGURED, track, wordingApproved: true };
  for (const [body, reason] of [
    [{ name: 'page_view', url: '/', consent: false }, 'consent_required'],
    [{ name: 'page_view', url: '/' }, 'consent_required'],
    [{ name: 'page_view', url: '/', consent: 'true' }, 'consent_required'],
    [{ name: 'not_a_real_event', url: '/', consent: true }, 'invalid_event'],
    [{ name: 'page_view', url: 'https://elsewhere.example/', consent: true }, 'invalid_event'],
  ]) {
    const r = await handleAnalyticsEvent({ ...base, body });
    assert.equal(r.body.tracked, false, JSON.stringify(body));
    assert.equal(r.body.reason, reason, JSON.stringify(body));
  }
  assert.equal(calls.length, 0);
  const noConfig = await handleAnalyticsEvent({
    env: {}, track, wordingApproved: true,
    body: { name: 'page_view', url: '/', consent: true },
  });
  assert.equal(noConfig.body.reason, 'not_configured');
  const wrongHost = await handleAnalyticsEvent({
    env: { UMAMI_URL: 'https://cloud.umami.is', UMAMI_WEBSITE_ID: 'x' },
    track, wordingApproved: true,
    body: { name: 'page_view', url: '/', consent: true },
  });
  assert.equal(wrongHost.body.reason, 'not_configured');
  const draft = await handleAnalyticsEvent({
    env: CONFIGURED, track,
    body: { name: 'page_view', url: '/', consent: true },
  });
  assert.equal(draft.body.reason, 'wording_not_approved');
  assert.equal(calls.length, 0);
  const ok = await handleAnalyticsEvent({
    ...base, body: { name: 'page_view', url: '/', consent: true },
  });
  assert.equal(ok.status, 200);
  assert.equal(ok.body.tracked, true);
  assert.deepEqual(calls, [{ name: 'page_view', url: '/', consent: true }]);
});

test('surface config names state only, never values', () => {
  const on = consentSurfaceConfig(CONFIGURED);
  assert.equal(on.configured, true);
  assert.equal(on.wordingApproved, false);
  assert.equal(on.draft, true);
  assert.equal(on.storageKey, ANALYTICS_CONSENT_KEY);
  assert.doesNotMatch(JSON.stringify(on), /site-id-for-test|gateway/);
  assert.equal(consentSurfaceConfig({}).configured, false);
  assert.equal(consentSurfaceConfig({ UMAMI_URL: CONFIGURED.UMAMI_URL }).configured, false);
});

test('client wiring is dormant gated and carries no live tag', () => {
  const appJs = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(appJs, new RegExp(ANALYTICS_CONSENT_KEY));
  assert.match(appJs, /wordingApproved/);
  assert.match(appJs, /\/api\/analytics\/event/);
  assert.doesNotMatch(appJs + page, /cloud\.umami\.is|gateway\.umami\.is|data-website-id/);
});

// Live server shape with no config: config route answers names only,
// event route refuses with zero vendor reach. A configured server
// still refuses while wording is draft, so nothing can go live by
// env alone.
let server, base, vendorCalls;
before(async () => {
  vendorCalls = [];
  server = createApp({
    env: { ...CONFIGURED },
    fetchImpl: async (url, opts) => {
      vendorCalls.push({ url, opts });
      return { ok: true, status: 200, json: async () => ({}), text: async () => '{}' };
    },
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('server routes: draft wording blocks the event, zero vendor calls', async () => {
  const cfg = await (await fetch(base + '/api/analytics/consent-config')).json();
  assert.equal(cfg.configured, true);
  assert.equal(cfg.wordingApproved, false);
  assert.equal(cfg.draft, true);
  assert.doesNotMatch(JSON.stringify(cfg), /site-id-for-test/);
  const post = (body) => fetch(base + '/api/analytics/event', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  });
  const noConsent = await post({ name: 'page_view', url: '/', consent: false });
  assert.equal((await noConsent.json()).reason, 'consent_required');
  const accepted = await post({ name: 'page_view', url: '/', consent: true });
  const acceptedBody = await accepted.json();
  assert.equal(acceptedBody.tracked, false);
  assert.equal(acceptedBody.reason, 'wording_not_approved');
  const smuggled = await post({ name: 'page_view', url: '/', consent: true, data: { email: 'a@b.ng' } });
  assert.equal(smuggled.status, 422);
  assert.equal(vendorCalls.length, 0);
});
