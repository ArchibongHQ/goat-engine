import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { buildOperations, summarizeBusiness } from '../god-mode.mjs';

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');

test('business summary computes joined metrics and keeps unknowns unknown', () => {
  const joined = summarizeBusiness({
    users: [{ id: 'u1', tier: 'odogwu' }, { id: 'u2', tier: 'free-trial' },
      { id: 'u3', tier: 'odogwu', status: 'cancelled' }],
    payments: [
      { userId: 'u1', amount: 5000, currency: 'NGN', status: 'paid' },
      { userId: 'u3', amount: 5000, currency: 'NGN', status: 'success' },
      { userId: 'u1', amount: 1000, currency: 'NGN', status: 'refunded' },
      { userId: 'u2', amount: 500, currency: 'NGN', status: 'credit_issued' },
      { userId: 'u2', amount: 700, currency: 'NGN', status: 'pending' },
    ],
    entitlements: [{ status: 'active' }, { status: 'revoked' }],
    costPerPaidUser: { NGN: 250 },
  });
  assert.equal(joined.state, 'joined');
  assert.equal(joined.revenueByCurrency.NGN, 10000);
  assert.equal(joined.paidUsers, 2);
  assert.equal(joined.conversionPercent, 66.7);
  assert.equal(joined.churnedUsers, 1);
  assert.equal(joined.refundsByCurrency.NGN, 1000);
  assert.equal(joined.creditsByCurrency.NGN, 500);
  assert.equal(joined.costPerPaidUser.NGN, 250);
  assert.equal(JSON.stringify(joined).includes('u1'), false);

  const unknown = summarizeBusiness({});
  assert.equal(unknown.state, 'unknown');
  assert.equal(unknown.revenueByCurrency, null);
  assert.equal(unknown.conversionPercent, null);
  assert.equal(unknown.churnPercent, null);
  assert.equal(unknown.costPerPaidUser, null);
  assert.match(unknown.note, /unknown/);
});

test('operations joins accuracy trend, receipts, pin usage and analytics state', () => {
  const ops = buildOperations({
    dailyRunsDir: null,
    injected: {
      runs: {},
      modelReceipts: [
        { model: 'gemini-x', feature: 'arbiter', tokens: 120, latencyMs: 800,
          pin: { model: 'gemini-x', active: true } },
        { model: 'gemini-x', feature: 'chat', tokens: 30, latencyMs: 200,
          fallback: true, fallbackReason: 'timeout' },
      ],
      businessMetrics: summarizeBusiness({ users: [], payments: [] }),
    },
  });
  assert.ok(Array.isArray(ops.internal.accuracyTrend));
  assert.ok('calibrationSplits' in ops.internal);
  assert.ok('engineComparison' in ops.internal);
  assert.equal(ops.internal.modelRouting.receiptRows.length, 2);
  assert.equal(ops.internal.modelRouting.pinUsage.pinnedCalls, 1);
  assert.equal(ops.internal.modelRouting.pinUsage.totalCalls, 2);
  assert.equal(ops.external.analytics.umami.state, 'unknown');
  assert.equal(ops.external.analytics.clarity.state, 'unknown');
  assert.match(ops.external.analytics.note, /unknown unless joined/);
  assert.equal(ops.internal.businessMetrics.state, 'joined');
});

test('page tables search, filter, sort, paginate and date-filter', () => {
  for (const marker of ['data-table-search', 'data-table-filter',
    'data-table-sort', 'data-table-page', 'data-table-date-from',
    'data-table-date-to', 'enhanceTables']) {
    assert.ok(html.includes(marker), `missing ${marker}`);
  }
});

test('page renders evaluations, accuracy, business and write controls', () => {
  for (const marker of [
    'Case collections', 'Paired difference', 'Hard invariants',
    'Hill climbing candidates', 'Judge and human agreement',
    'Poisoned content cases', 'Budget alert', 'Margin record',
    'Run regression gate', '/api/evaluations/regression-gate',
    'Accuracy trend', 'Calibration splits', 'Engine comparison',
    'Revenue', 'Conversion', 'Churn', 'Credits', 'Refunds',
    'Cost per paid user', 'Umami counting', 'Clarity behaviour',
    'Model receipts', 'Pin usage', 'Pin a model',
    '/api/trinity/model-pin', 'Stale evidence',
    'data-motion-pause', 'prefers-reduced-motion',
  ]) {
    assert.ok(html.includes(marker), `missing ${marker}`);
  }
  assert.equal(html.includes('id="motionPause"'), false,
    'duplicate motion pause id must go');
});
