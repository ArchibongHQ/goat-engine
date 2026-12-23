import test from 'node:test';
import assert from 'node:assert/strict';
import { deliveryMetrics } from '../delivery-metrics.mjs';
import { perfBaseline, compareBaseline, countComposeServices } from '../perf-baseline.mjs';
import { createQueryCounter, fingerprint } from '../query-counter.mjs';

test('ARCH-032 delivery numbers come from records with known answers', () => {
  const result = deliveryMetrics({
    windowDays: 14,
    deploys: [
      { id: 'd1', commitAt: '2026-12-01T00:00:00Z', deployedAt: '2026-12-01T02:00:00Z' },
      { id: 'd2', commitAt: '2026-12-02T00:00:00Z', deployedAt: '2026-12-02T06:00:00Z', failed: true },
    ],
    incidents: [
      { id: 'i1', detectedAt: '2026-12-03T00:00:00Z', restoredAt: '2026-12-03T01:00:00Z' },
      { id: 'i2', detectedAt: '2026-12-04T00:00:00Z', restoredAt: '2026-12-04T03:00:00Z' },
    ],
    escapedDefects: [
      { id: 'e1', foundAt: '2026-12-05T00:00:00Z', severity: 'high' },
      { id: 'e2', foundAt: '2026-12-06T00:00:00Z', severity: 'high' },
      { id: 'e3', foundAt: '2026-12-07T00:00:00Z', severity: 'low' },
    ],
  });
  assert.equal(result.deployFrequencyPerWeek, 1);
  assert.equal(result.leadTimeHoursMedian, 4);
  assert.equal(result.changeFailureRate, 0.5);
  assert.equal(result.restoreHoursMedian, 2);
  assert.equal(result.escapedDefectCount, 3);
  assert.deepEqual(result.escapedBySeverity, { high: 2, low: 1 });
  assert.deepEqual(result.errors, []);
});

test('ARCH-032 empty records measure zero events, missing records stay unmeasured', () => {
  const empty = deliveryMetrics({ windowDays: 28, deploys: [], incidents: [], escapedDefects: [] });
  assert.equal(empty.deployFrequencyPerWeek, 0);
  assert.equal(empty.leadTimeHoursMedian, null);
  assert.equal(empty.escapedDefectCount, 0);
  const missing = deliveryMetrics({});
  assert.equal(missing.deployFrequencyPerWeek, null);
  assert.equal(missing.escapedDefectCount, null);
  assert.ok(missing.reasons.length >= 3);
  const broken = deliveryMetrics({ windowDays: 7,
    deploys: [{ id: 'bad', commitAt: '2026-12-02T00:00:00Z', deployedAt: '2026-12-01T00:00:00Z' }] });
  assert.equal(broken.errors.length, 1);
});

test('PERF baseline measures every identifier and compare shows movement', () => {
  const baseline = perfBaseline(new URL('../../..', import.meta.url).pathname);
  for (let n = 1; n <= 10; n += 1) {
    const id = `PERF-${String(n).padStart(3, '0')}`;
    assert.ok(baseline[id], `missing ${id}`);
    assert.ok(baseline[id].measured, `missing measured block for ${id}`);
    assert.match(baseline[id].held, /final performance pass/);
  }
  assert.ok(baseline['PERF-001'].measured.bytes > 100000);
  assert.equal(baseline['PERF-004'].measured.queryCounterWiredInApp, false);
  const changed = structuredClone(baseline);
  changed['PERF-001'].measured.bytes -= 1000;
  const rows = compareBaseline(baseline, changed);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].delta, -1000);
});

test('PERF-004 query counter counts shapes per route and survives errors', async () => {
  assert.equal(fingerprint("select * from users where id = 42 and name = 'Ada'"),
    'select * from users where id = ? and name = ?');
  const counter = createQueryCounter();
  const query = counter.wrap(async (sql) => {
    if (sql.includes('boom')) throw new Error('injected failure');
    return [];
  });
  await counter.run('GET /board', async () => {
    await query('select * from slips where user_id = 1');
    await query('select * from slips where user_id = 2');
    await query('select * from slips where user_id = 3');
    await assert.rejects(query('select boom from x'));
  });
  await counter.run('GET /home', async () => {
    await query('select * from slips where user_id = 9');
  });
  assert.equal(counter.totalCalls('GET /board'), 4);
  assert.equal(counter.totalCalls('GET /home'), 1);
  const boardShape = counter.snapshot()
    .find((row) => row.route === 'GET /board' && row.shape.includes('slips'));
  assert.equal(boardShape.calls, 3);
  assert.equal(counter.snapshot().reduce((sum, row) => sum + row.errors, 0), 1);
  // No literal value is recorded in any shape.
  assert.equal(JSON.stringify(counter.snapshot()).includes('user_id = 1'), false);
});

test('PERF-010 compose counter counts services, not volumes', () => {
  const compose = ['services:', '  web:', '    image: app', '  worker:',
    '    image: app', 'volumes:', '  app-data:', 'networks:', '  front:'].join('\n');
  assert.equal(countComposeServices(compose), 2);
  assert.equal(countComposeServices('volumes:\n  app-data:'), 0);
  assert.equal(countComposeServices(''), 0);
});
