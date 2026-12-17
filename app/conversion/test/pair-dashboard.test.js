import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createPairTelemetry } from '../src/ops.js';
import {
  buildPairDashboard,
  pairDashboardFromTelemetry,
  renderPairDashboardHtml,
} from '../src/pair-dashboard.js';

const row = (extra = {}) => ({
  pair: 'sportybet-ng->bet9ja',
  attempts: 10, complete: 8, partial: 1, failed: 1, cachedHits: 2,
  successRate: 0.9, avgLatencyMs: 120, lastFailureClass: 'mapping',
  consecutiveFailures: 0, ...extra,
});
const AT = '2026-12-17T22:40:00.000Z';

// CP-38 dashboard surface: the pair summary an operator can read.
// Offline view model plus HTML. Counts and flags only.
test('empty summary is an honest empty dashboard, not invented rows', () => {
  const dash = buildPairDashboard([], { generatedAt: AT });
  assert.equal(dash.generatedAt, AT);
  assert.deepEqual(dash.rows, []);
  assert.equal(dash.totals.pairs, 0);
  assert.equal(dash.totals.attempts, 0);
  assert.equal(dash.totals.successRate, null);
  assert.match(renderPairDashboardHtml(dash), /No conversion attempts recorded yet/);
});

test('health classes: broken at the alert streak, degraded, healthy, idle', () => {
  const dash = buildPairDashboard([
    row({ pair: 'a->healthy' }),
    row({ pair: 'a->idle', attempts: 0, complete: 0, partial: 0, failed: 0, cachedHits: 3, successRate: null, avgLatencyMs: null, lastFailureClass: null }),
    row({ pair: 'a->broken', attempts: 3, complete: 0, partial: 0, failed: 3, consecutiveFailures: 3, lastFailureClass: 'adapter-killed' }),
    row({ pair: 'a->wobbling', consecutiveFailures: 1 }),
    row({ pair: 'a->weak', attempts: 10, complete: 5, partial: 0, failed: 5 }),
  ], { generatedAt: AT });
  assert.deepEqual(dash.rows.map((r) => [r.pair, r.health]), [
    ['a->broken', 'broken'],
    ['a->weak', 'degraded'],
    ['a->wobbling', 'degraded'],
    ['a->healthy', 'healthy'],
    ['a->idle', 'idle'],
  ]);
  assert.equal(dash.totals.broken, 1);
  assert.equal(dash.totals.degraded, 2);
  assert.equal(dash.totals.healthy, 1);
  assert.equal(dash.totals.idle, 1);
});

test('totals add up and the rate is recomputed, never trusted from input', () => {
  const dash = buildPairDashboard([
    row({ successRate: 1 }),
    row({ pair: 'a->b', attempts: 10, complete: 0, partial: 0, failed: 10, successRate: 1, cachedHits: 0 }),
  ], { generatedAt: AT });
  assert.equal(dash.totals.attempts, 20);
  assert.equal(dash.totals.complete, 8);
  assert.equal(dash.totals.partial, 1);
  assert.equal(dash.totals.failed, 11);
  assert.equal(dash.totals.cachedHits, 2);
  assert.equal(dash.totals.successRate, 9 / 20);
  const weak = dash.rows.find((r) => r.pair === 'a->b');
  assert.equal(weak.successRate, 0);
  assert.equal(weak.successRatePct, '0.0%');
});

test('only whitelisted fields survive: no user, code, leg or secret rides along', () => {
  const dash = buildPairDashboard([
    row({ userId: 'user-9', code: 'ABC123', legs: [{ fixtureId: 'f1' }], secret: 'whsec_x', requestId: 'r1' }),
  ], { generatedAt: AT });
  const text = JSON.stringify(dash);
  for (const banned of ['user-9', 'ABC123', 'whsec_x', 'fixtureId', 'requestId']) {
    assert.equal(text.includes(banned), false, banned);
  }
  assert.deepEqual(Object.keys(dash.rows[0]).sort(), [
    'attempts', 'avgLatencyMs', 'cachedHits', 'complete', 'consecutiveFailures',
    'failed', 'health', 'lastFailureClass', 'pair', 'partial',
    'successRate', 'successRatePct',
  ]);
});

test('malformed counts clamp to safe integers and bad input refuses', () => {
  const dash = buildPairDashboard([
    row({ attempts: -4, complete: Number.NaN, partial: 1.9, failed: Infinity, avgLatencyMs: -50, consecutiveFailures: 'x' }),
  ], { generatedAt: AT });
  const [r] = dash.rows;
  assert.equal(r.attempts, 0);
  assert.equal(r.complete, 0);
  assert.equal(r.partial, 1);
  assert.equal(r.failed, 0);
  assert.equal(r.avgLatencyMs, null);
  assert.equal(r.consecutiveFailures, 0);
  assert.equal(r.health, 'idle');
  assert.throws(() => buildPairDashboard('nope'), TypeError);
  assert.throws(() => buildPairDashboard([null]), TypeError);
  assert.throws(() => buildPairDashboard([{ attempts: 1 }]), TypeError);
});

test('html escapes pair and failure class, carries no script', () => {
  const dash = buildPairDashboard([
    row({ pair: '<script>alert(1)</script>', lastFailureClass: '"><img src=x onerror=alert(1)>' }),
  ], { generatedAt: AT });
  const html = renderPairDashboardHtml(dash);
  assert.equal(html.includes('<script>'), false);
  assert.equal(html.includes('<img'), false);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /90\.0%/);
  assert.match(html, /120 ms/);
  assert.match(html, /healthy/);
});

test('html names broken routes first and shows the streak', () => {
  const dash = buildPairDashboard([
    row({ pair: 'a->ok' }),
    row({ pair: 'a->down', attempts: 4, complete: 1, partial: 0, failed: 3, consecutiveFailures: 3, lastFailureClass: 'transport' }),
  ], { generatedAt: AT });
  const html = renderPairDashboardHtml(dash);
  assert.ok(html.indexOf('a-&gt;down') < html.indexOf('a-&gt;ok'));
  assert.match(html, /broken/);
  assert.match(html, /3 straight failures/);
  assert.match(html, /1 broken/);
});

test('telemetry seam: summary feeds the dashboard end to end', () => {
  const tel = createPairTelemetry({ now: () => 42 });
  for (let i = 0; i < 3; i++) {
    tel.record({ requestId: `r${i}`, pair: 'a->b', status: 'failed', legsTotal: 1, legsOk: 0, skippedReasons: ['x'], latencyMs: 30, failureClass: 'transport' });
  }
  tel.record({ requestId: 'r9', pair: 'a->c', status: 'complete', legsTotal: 1, legsOk: 1, skippedReasons: [], latencyMs: 10, failureClass: 'none' });
  const dash = pairDashboardFromTelemetry(tel, { generatedAt: AT });
  assert.equal(dash.rows[0].pair, 'a->b');
  assert.equal(dash.rows[0].health, 'broken');
  assert.equal(dash.rows[1].health, 'healthy');
  assert.equal(JSON.stringify(dash).includes('requestId'), false);
  assert.throws(() => pairDashboardFromTelemetry(null), TypeError);
  assert.throws(() => pairDashboardFromTelemetry({}), TypeError);
});

test('alert threshold is honoured, so the dashboard matches the alert rule', () => {
  const rows = [row({ consecutiveFailures: 2 })];
  assert.equal(buildPairDashboard(rows, { generatedAt: AT }).rows[0].health, 'degraded');
  assert.equal(buildPairDashboard(rows, { generatedAt: AT, alertThreshold: 2 }).rows[0].health, 'broken');
  assert.throws(() => buildPairDashboard(rows, { alertThreshold: 0 }), TypeError);
});
