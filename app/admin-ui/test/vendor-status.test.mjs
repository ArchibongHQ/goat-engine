import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const SECRET = 'fake_fake_fake_not_a_real_secret';

async function start() {
  const server = createApp({
    now: () => new Date('2026-12-20T21:00:00.000Z'),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GEMINI_API_KEY: SECRET,
      RESEND_API_KEY: SECRET,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    },
    seed: {
      costFeed: [
        { vendor: 'Gemini', spent: 4, cap: 25, currency: 'USD', source: 'labelled-test-feed', asOf: '2026-12-20T20:00:00.000Z' },
        { vendor: 'Resend', spent: 1, cap: 10, currency: 'USD', source: 'labelled-test-feed', asOf: '2026-12-10T20:00:00.000Z' },
      ],
    },
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return { server, base: `http://127.0.0.1:${server.address().port}` };
}

async function call(base, path, { method = 'GET', token, body } = {}) {
  const res = await fetch(base + path, {
    method,
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}

test('vendor status joins setting presence and feed freshness without leaking values', async () => {
  const app = await start();
  try {
    const login = await call(app.base, '/api/auth/login', {
      method: 'POST', body: { username: 'viewer', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    const r = await call(app.base, '/api/vendors', { token: login.body.token });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(JSON.stringify(r.body).includes(SECRET), false);
    const byName = Object.fromEntries(r.body.vendors.map((v) => [v.name, v]));
    assert.equal(byName.Gemini.configured, true);
    assert.equal(byName.Gemini.status, 'feed_reporting');
    assert.equal(byName.Gemini.health, 'reporting');
    assert.equal(byName.Gemini.lastFeedReport, '2026-12-20T20:00:00.000Z');
    assert.equal(byName.Gemini.capHeadroom, 21);
    assert.equal(byName.Resend.health, 'stale');
    assert.equal(byName.Clerk.configured, false);
    assert.equal(byName.Clerk.status, 'placeholder_not_configured');
    assert.equal(byName.Clerk.health, 'unknown');
    assert.equal(byName.Clerk.lastFeedReport, null);
    assert.equal(r.body.summary.configured, 2);
    assert.equal(r.body.summary.reporting, 1);
    assert.equal(r.body.summary.stale, 1);
    const overview = await call(app.base, '/api/overview', { token: login.body.token });
    assert.equal(overview.status, 200, JSON.stringify(overview.body));
    assert.equal(overview.body.vendorsNotConfigured, r.body.summary.total - 2);
  } finally {
    app.server.close();
  }
});
