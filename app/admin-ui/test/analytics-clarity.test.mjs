// Analytics tab: one God Mode tab with two sub-tabs. Umami counts
// visits, pages, referrers, and events as light aggregate numbers.
// Microsoft Clarity shows session recordings, heatmaps, rage clicks,
// dead clicks, excessive scrolling, and JavaScript errors as heavy
// behaviour evidence. Counting access and recording access are granted
// separately inside the one tab, and the owner is unfettered on both.
// Until the owner creates the Clarity project and supplies its project
// identifier, the Clarity sub-tab shows an honest not connected state.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  ANALYTICS_SECTION, UMAMI_VIEW_PERMISSION, CLARITY_VIEW_PERMISSION,
  CLARITY_CONFIGURE_PERMISSION, canUseAnalytics, buildAnalytics,
  validClarityProjectId, clarityDeepLinks, clarityTag, MASKING_RULES,
  CLARITY_NOT_CONNECTED_STEP,
} from '../analytics.mjs';
import { createApp, ROUTES } from '../server.mjs';

const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');

test('one Analytics tab holds two sub-tabs, not two separate tabs', () => {
  assert.equal(ANALYTICS_SECTION, 'analytics');
  assert.match(page, /\['analytics', 'Analytics', '\/api\/analytics'\]/);
  assert.doesNotMatch(page, /\['clarity',/);
  assert.doesNotMatch(page, /\['umami',/);
  assert.match(page, /data-analytics-subtab="umami"/);
  assert.match(page, /data-analytics-subtab="clarity"/);
  assert.match(page, /Umami counting/);
  assert.match(page, /Clarity behaviour/);
});

test('counting and recording permissions are separate, owner unfettered', () => {
  const owner = { id: 'owner-1', role: 'owner', permissions: [] };
  assert.equal(canUseAnalytics(owner, UMAMI_VIEW_PERMISSION), true);
  assert.equal(canUseAnalytics(owner, CLARITY_VIEW_PERMISSION), true);
  assert.equal(canUseAnalytics(owner, CLARITY_CONFIGURE_PERMISSION), true);
  const counter = { id: 'a1', role: 'admin', permissions: [UMAMI_VIEW_PERMISSION] };
  assert.equal(canUseAnalytics(counter, UMAMI_VIEW_PERMISSION), true);
  assert.equal(canUseAnalytics(counter, CLARITY_VIEW_PERMISSION), false);
  const recorder = { id: 'a2', role: 'admin', permissions: [CLARITY_VIEW_PERMISSION] };
  assert.equal(canUseAnalytics(recorder, CLARITY_VIEW_PERMISSION), true);
  assert.equal(canUseAnalytics(recorder, UMAMI_VIEW_PERMISSION), false);
  assert.equal(canUseAnalytics(recorder, CLARITY_CONFIGURE_PERMISSION), false);
  const viewer = { id: 'v1', role: 'viewer', permissions: [CLARITY_VIEW_PERMISSION] };
  assert.equal(canUseAnalytics(viewer, CLARITY_VIEW_PERMISSION), false);
});

test('not connected state names the exact owner step and invents no numbers', () => {
  const view = buildAnalytics({ env: {}, clarityProjectId: null });
  assert.equal(view.section, 'analytics');
  assert.deepEqual(view.subTabs.map((s) => s.id), ['umami', 'clarity']);
  assert.equal(view.umami.state, 'not_connected');
  assert.equal(view.clarity.state, 'not_connected');
  assert.equal(view.clarity.ownerStep, CLARITY_NOT_CONNECTED_STEP);
  assert.match(view.clarity.ownerStep, /clarity\.microsoft\.com/);
  assert.match(view.clarity.ownerStep, /project identifier/);
  for (const name of ['sessionRecordings', 'heatmaps', 'rageClicks',
    'deadClicks', 'excessiveScrolling', 'javascriptErrors']) {
    assert.equal(view.clarity.summary[name], null, name);
  }
  assert.deepEqual(view.clarity.deepLinks, []);
});

test('connected state deep links into Clarity and keeps Umami beside it', () => {
  const view = buildAnalytics({
    env: { UMAMI_WEBSITE_ID: 'site-123', UMAMI_URL: 'https://cloud.umami.is' },
    clarityProjectId: 'abc123xyz9',
  });
  // Test change reason, lane 4506: a website identifier alone is
  // configuration, not proof an event arrived. Connected now needs
  // a dated readback, so this fixture reads configured, not verified.
  assert.equal(view.umami.state, 'configured_not_verified');
  assert.equal(view.umami.configured, true);
  assert.equal(view.umami.verified, false);
  assert.equal(view.umami.lastVerifiedAt, null);
  assert.equal(view.umami.verification.reason, 'readback_missing');
  assert.equal(view.clarity.state, 'connected');
  const links = Object.fromEntries(view.clarity.deepLinks.map((l) => [l.id, l.url]));
  assert.equal(links.dashboard,
    'https://clarity.microsoft.com/projects/view/abc123xyz9/dashboard');
  assert.match(links.recordings, /\/recordings$/);
  assert.match(links.heatmaps, /\/heatmaps$/);
  assert.match(links.insights, /\/insights$/);
  assert.deepEqual(clarityDeepLinks('bad id!'), []);
  assert.equal(validClarityProjectId('abc123xyz9'), true);
  assert.equal(validClarityProjectId('bad id!'), false);
  assert.equal(validClarityProjectId(''), false);
});

test('Umami connected needs a dated readback for the same website', () => {
  const env = { UMAMI_WEBSITE_ID: 'site-123' };
  const now = Date.parse('2026-12-28T00:00:00.000Z');
  const verified = buildAnalytics({
    env, now,
    umamiReadback: {
      ok: true, websiteId: 'site-123',
      verifiedAt: '2026-12-27T10:30:00.000Z',
    },
  });
  assert.equal(verified.umami.state, 'connected');
  assert.equal(verified.umami.configured, true);
  assert.equal(verified.umami.verified, true);
  assert.equal(verified.umami.lastVerifiedAt, '2026-12-27T10:30:00.000Z');
  assert.equal(verified.umami.verification.reason, null);
  assert.match(verified.umami.note, /2026-12-27/);

  const cases = [
    [{ ok: true, websiteId: 'other-site', verifiedAt: '2026-12-27T10:30:00.000Z' },
      'readback_website_mismatch'],
    [{ ok: false, websiteId: 'site-123', verifiedAt: '2026-12-27T10:30:00.000Z' },
      'readback_failed'],
    [{ ok: true, websiteId: 'site-123', verifiedAt: 'not-a-date' },
      'readback_date_invalid'],
    [{ ok: true, websiteId: 'site-123', verifiedAt: '2026-12-29T10:30:00.000Z' },
      'readback_date_future'],
  ];
  for (const [umamiReadback, reason] of cases) {
    const view = buildAnalytics({ env, now, umamiReadback });
    assert.equal(view.umami.state, 'configured_not_verified', reason);
    assert.equal(view.umami.verified, false, reason);
    assert.equal(view.umami.lastVerifiedAt, null, reason);
    assert.equal(view.umami.verification.reason, reason);
    assert.doesNotMatch(JSON.stringify(view.umami), /other-site/);
  }

  const blank = buildAnalytics({
    env: { UMAMI_WEBSITE_ID: '   ' }, now,
    umamiReadback: {
      ok: true, websiteId: 'site-123',
      verifiedAt: '2026-12-27T10:30:00.000Z',
    },
  });
  assert.equal(blank.umami.state, 'not_connected');
  assert.equal(blank.umami.configured, false);
  assert.equal(blank.umami.verified, false);
  assert.equal(blank.umami.lastVerifiedAt, null);
});

test('tag loads only with consent and configuration, masking always named', () => {
  assert.equal(clarityTag({ consent: false, projectId: 'abc123xyz9' }).script, null);
  assert.equal(clarityTag({ consent: true, projectId: null }).script, null);
  assert.equal(clarityTag({ consent: true, projectId: 'bad id!' }).script, null);
  const tag = clarityTag({ consent: true, projectId: 'abc123xyz9' });
  assert.equal(tag.script, 'https://www.clarity.ms/tag/abc123xyz9');
  assert.equal(tag.consentGated, true);
  const rules = MASKING_RULES.map((r) => r.selector).join(' ');
  assert.match(rules, /data-clarity-mask/);
  assert.match(rules, /password/);
  assert.match(rules, /data-slip-code/);
  assert.match(rules, /data-account-field/);
  assert.ok(MASKING_RULES.every((r) => r.attribute === 'data-clarity-mask'));
});

test('routes are in the manifest with admin minimum and step-up configure', () => {
  assert.ok(ROUTES.some((r) => r.method === 'GET' && r.path === '/api/analytics'));
  assert.ok(ROUTES.some((r) => r.method === 'POST'
    && r.path === '/api/analytics/clarity-project' && r.stepUp === true));
});

async function withServer(seed, env, fn) {
  const server = createApp({
    env: { ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder', ...env },
    seed,
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { await fn(base); } finally { server.close(); }
}
const login = async (base, username) => {
  const res = await fetch(base + '/api/auth/login', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ username, password: 'local-admin-placeholder' }),
  });
  return (await res.json()).token;
};
const get = (base, path, token) => fetch(base + path, {
  headers: { authorization: 'Bearer ' + token },
});

test('server filters sub-tabs by permission and audits the view', async () => {
  await withServer(
    { analyticsPermissions: { 'local-admin': [UMAMI_VIEW_PERMISSION] } }, {},
    async (base) => {
      const token = await login(base, 'admin');
      const res = await get(base, '/api/analytics', token);
      assert.equal(res.status, 200);
      const body = await res.json();
      assert.equal(body.umami.state, 'not_connected');
      assert.equal(body.clarity.state, 'not_permitted');
      assert.equal(body.clarity.summary, undefined);
      const viewer = await login(base, 'viewer');
      assert.equal((await get(base, '/api/analytics', viewer)).status, 403);
      assert.equal((await fetch(base + '/api/analytics')).status, 401);
    });
});

test('owner setting captures the project identifier, never hard coded', async () => {
  await withServer({}, {}, async (base) => {
    const token = await login(base, 'owner');
    const before = await (await get(base, '/api/analytics', token)).json();
    assert.equal(before.clarity.state, 'not_connected');
    assert.match(before.clarity.ownerStep, /clarity\.microsoft\.com/);
    await fetch(base + '/api/auth/step-up', {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token },
      body: JSON.stringify({ password: 'local-admin-placeholder' }),
    });
    const bad = await fetch(base + '/api/analytics/clarity-project', {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token },
      body: JSON.stringify({ projectId: 'bad id!', reason: 'connecting Clarity' }),
    });
    assert.equal(bad.status, 422);
    const ok = await fetch(base + '/api/analytics/clarity-project', {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token },
      body: JSON.stringify({ projectId: 'abc123xyz9', reason: 'connecting Clarity' }),
    });
    assert.equal(ok.status, 200);
    const after = await (await get(base, '/api/analytics', token)).json();
    assert.equal(after.clarity.state, 'connected');
    assert.ok(after.clarity.deepLinks.length >= 4);
  });
});

test('phone layout rules keep the Analytics tab free of sideways overflow', () => {
  assert.match(page, /\.subtabs \{ display:flex; flex-wrap:wrap;/);
  assert.match(page, /\.analytics-panel \{ max-width:100%; overflow-wrap:anywhere; \}/);
});
