// Microsoft Clarity public tag: consent first, configuration second,
// masking always. No consent means no script. No project identifier
// means no script. Subscriber personal data, slip codes, and account
// fields are masked by name before the tag can load.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  clarityPublicConfig, clarityLoaderSource, MASKING_SELECTORS,
} from '../clarity-tag.mjs';
import { createApp } from '../server.mjs';

const appJs = readFileSync(new URL('../app.js', import.meta.url), 'utf8');

test('public config is disabled until a valid project identifier exists', () => {
  assert.deepEqual(clarityPublicConfig({}), {
    enabled: false, projectId: null, consentRequired: true,
  });
  assert.equal(clarityPublicConfig({ CLARITY_PROJECT_ID: 'bad id!' }).enabled, false);
  const on = clarityPublicConfig({ CLARITY_PROJECT_ID: 'abc123xyz9' });
  assert.equal(on.enabled, true);
  assert.equal(on.projectId, 'abc123xyz9');
});

test('loader checks consent before fetching config or injecting the tag', () => {
  const src = clarityLoaderSource();
  assert.match(src, /goatAnalyticsConsent/);
  assert.ok(src.indexOf('goatAnalyticsConsent') < src.indexOf('clarity.ms/tag'));
  assert.match(src, /consentv2/);
  assert.match(src, /analytics_Storage:'granted'/);
  assert.match(src, /ad_Storage:'denied'/);
  for (const selector of MASKING_SELECTORS) {
    assert.ok(src.includes(selector) || src.includes(JSON.stringify(selector).slice(1, -1)), selector);
  }
  assert.match(src, /data-clarity-mask/);
});

test('masking selectors cover personal data, slip codes, account fields', () => {
  const joined = MASKING_SELECTORS.join(' ');
  assert.match(joined, /data-personal-data/);
  assert.match(joined, /data-slip-code/);
  assert.match(joined, /data-account-field/);
  assert.match(joined, /password/);
});

test('public page carries the consent gated injection point', () => {
  assert.match(appJs, /goatAnalyticsConsent/);
  assert.match(appJs, /\/api\/analytics\/clarity-config/);
});

async function withServer(env, fn) {
  const server = createApp({ env: { ...env } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { await fn(base); } finally { server.close(); }
}

test('config route and content security policy widen only when configured', async () => {
  await withServer({}, async (base) => {
    const res = await fetch(base + '/api/analytics/clarity-config');
    assert.equal(res.status, 200);
    assert.equal((await res.json()).enabled, false);
    assert.doesNotMatch(res.headers.get('content-security-policy'), /clarity\.ms/);
  });
  await withServer({ CLARITY_PROJECT_ID: 'abc123xyz9' }, async (base) => {
    const res = await fetch(base + '/api/analytics/clarity-config');
    const body = await res.json();
    assert.equal(body.enabled, true);
    assert.equal(body.projectId, 'abc123xyz9');
    assert.match(res.headers.get('content-security-policy'),
      /script-src 'self' https:\/\/www\.clarity\.ms/);
  });
});
