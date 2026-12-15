import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DECISIONS_2026_12_15 } from './decisions.js';

test('15 Dec 2026 decisions: promotion bar, deploy stack, vendors', () => {
  assert.equal(DECISIONS_2026_12_15.promotion.minScoredDays, 7);
  assert.equal(DECISIONS_2026_12_15.promotion.minPairedPicks, 3000);
  assert.deepEqual(DECISIONS_2026_12_15.deploy, {
    host: 'hetzner-frankfurt', deployer: 'coolify-or-dokploy',
    analytics: 'umami', sessionReplay: 'microsoft-clarity',
    dashboards: 'metabase', timing: 'when-ready-to-deploy',
  });
  assert.deepEqual(DECISIONS_2026_12_15.vendors, {
    database: 'neon', auth: 'clerk', email: 'resend',
    cache: 'upstash', errors: 'sentry', productAnalytics: 'umami-clarity-metabase',
  });
  assert.equal(DECISIONS_2026_12_15.challenge.maxPerDay, 5);
  assert.equal(DECISIONS_2026_12_15.challenge.onePerCategory, true);
  assert.equal(DECISIONS_2026_12_15.challenge.prizeDoubling, 'literal');
});
