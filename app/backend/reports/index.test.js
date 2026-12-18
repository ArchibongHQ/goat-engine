import { test } from 'node:test';
import assert from 'node:assert/strict';
import { decideReportAccess } from './index.js';

const base = { publishedAtMs: 1_000_000, nowMs: 1_000_000 + 120_000 };

test('unauthenticated is denied', () => {
  const d = decideReportAccess({ ...base });
  assert.equal(d.allowed, false);
  assert.equal(d.status, 401);
});

test('free trial gets preview only', () => {
  const d = decideReportAccess({
    ...base, userId: 'u1', tier: 'free-trial', subscriptionActive: true,
  });
  assert.equal(d.allowed, false);
  assert.equal(d.reason, 'free_preview_only');
});

test('inactive paid subscription is denied', () => {
  const d = decideReportAccess({
    ...base, userId: 'u1', tier: 'jjc', subscriptionActive: false,
  });
  assert.equal(d.reason, 'subscription_inactive');
});

test('paid tiers entitled after delay, jjc waits 60s', () => {
  const early = decideReportAccess({
    userId: 'u1', tier: 'jjc', subscriptionActive: true,
    publishedAtMs: 1_000_000, nowMs: 1_030_000,
  });
  assert.equal(early.reason, 'tier_delay_pending');
  for (const tier of ['jjc', 'obong-owo', 'odogwu']) {
    const d = decideReportAccess({
      ...base, userId: 'u1', tier, subscriptionActive: true,
    });
    assert.equal(d.allowed, true, tier);
  }
});

test('early board is top tier only', () => {
  const jjc = decideReportAccess({
    ...base, userId: 'u1', tier: 'jjc', subscriptionActive: true,
    early: true,
  });
  assert.equal(jjc.reason, 'early_top_tier_only');
  const top = decideReportAccess({
    ...base, userId: 'u1', tier: 'odogwu', subscriptionActive: true,
    early: true,
  });
  assert.equal(top.allowed, true);
});
