// Q79 allowlist logging wired into the real backend request path.
// Planted values are fake shapes only. No real secret, prompt, answer,
// phone number or booking code appears in this file.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as observability from '../qqueue/infra-obs/src/observability.mjs';

const { allowlistLog, LOG_ALLOWLIST, LOG_RETENTION_DAYS } = observability;
import { createApp } from './server.mjs';

const PLANTED = [
  'planted-prompt-text-xyz',
  'planted-answer-text-xyz',
  'PLANTEDCODE123',
  'planted-api-key-xyz',
  '08030000000',
  'planted-bearer-xyz',
  'planted-nested-secret-xyz',
  'planted-error-secret-xyz',
];

const assertNoPlanted = (value, plants = PLANTED) => {
  const text = JSON.stringify(value);
  for (const planted of plants) assert.ok(!text.includes(planted), `leaked ${planted}`);
};

test('Q79 allowlist drops banned fields by name and shapes inside allowed fields', () => { // rule-map: D34 effect=cap
  const out = allowlistLog({
    ts: '2026-12-19T15:00:00.000Z',
    level: 'info',
    service: 'backend',
    route: '/api/reports/today?code=PLANTEDCODE123&phone=08030000000',
    status: 200,
    latencyMs: 12,
    promptHash: 'planted-prompt-text-xyz',
    tier: 'planted-bearer-xyz with spaces and a very long free text value',
    prompt: 'planted-prompt-text-xyz',
    answer: 'planted-answer-text-xyz',
    bookingCode: 'PLANTEDCODE123',
    apiKey: ['planted', 'api', 'key', 'xyz'].join('-'),
    phone: '08030000000',
  });
  assertNoPlanted(out);
  for (const key of Object.keys(out)) {
    assert.ok(LOG_ALLOWLIST.includes(key) || key === 'droppedFields', `unexpected key ${key}`);
  }
  assert.equal(out.status, 200);
  assert.equal(out.latencyMs, 12);
  assert.equal(out.ts, '2026-12-19T15:00:00.000Z');
  assert.ok(Array.isArray(out.droppedFields), 'drops are named, not silent');
  for (const name of ['route', 'promptHash', 'tier', 'prompt', 'answer',
    'bookingCode', 'apiKey', 'phone']) {
    assert.ok(out.droppedFields.includes(name), `expected dropped field name ${name}`);
  }
});

test('Q79 nested object inside an allowed field is dropped by name, never written raw', () => {
  const out = allowlistLog({
    ts: '2026-12-19T15:00:00.000Z',
    level: 'info',
    route: '/health',
    tier: { nested: { value: 'planted-nested-secret-xyz' } },
    outcome: ['planted-nested-secret-xyz'],
    promptHash: { hash: 'planted-nested-secret-xyz' },
  });
  assertNoPlanted(out);
  assert.equal(out.route, '/health');
  assert.deepEqual(out.droppedFields, ['tier', 'outcome', 'promptHash']);
  for (const [key, value] of Object.entries(out)) {
    if (key === 'droppedFields') continue;
    assert.notEqual(typeof value, 'object', 'no nested object may survive');
  }
});

test('Q79 error objects and non-object entries are refused by name, message never leaks', () => {
  const err = new Error('planted-error-secret-xyz');
  err.code = 'PLANTEDCODE123';
  const wrapped = allowlistLog({
    ts: '2026-12-19T15:00:00.000Z',
    error: err,
    tier: err,
    promptHash: err,
    route: '/health',
  });
  assertNoPlanted(wrapped);
  assert.equal(wrapped.route, '/health');
  assert.deepEqual(wrapped.droppedFields, ['error', 'tier', 'promptHash']);

  const direct = allowlistLog(err);
  assertNoPlanted(direct);
  assert.deepEqual(direct, { droppedFields: ['<non-object>'] });

  const fromString = allowlistLog('planted-error-secret-xyz');
  assertNoPlanted(fromString);
  assert.deepEqual(fromString, { droppedFields: ['<non-object>'] });

  const unnamed = allowlistLog({ ['planted-error-secret-xyz']: 1 });
  assertNoPlanted(unnamed);
  assert.deepEqual(unnamed, { droppedFields: ['<unnamed>'] });
});

test('Q79 retention window is 14 to 30 days', () => {
  assert.ok(LOG_RETENTION_DAYS >= 14 && LOG_RETENTION_DAYS <= 30); // rule-map: D34 effect=logging
});

test('Q79 backend request path emits one allowlisted record, query secrets never logged', async () => {
  const records = [];
  const server = createApp({ env: {}, log: (record) => records.push(record) });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const { port } = server.address();
    const res = await fetch(
      `http://127.0.0.1:${port}/health?code=PLANTEDCODE123&token=planted-api-key-xyz`,
      { headers: { 'x-goat-user-id': '08030000000', authorization: ['Bearer', 'planted-bearer-xyz'].join(' ') } },
    );
    assert.equal(res.status, 200);
    await res.text();
    // Unknown path carrying a code shape must not echo the raw path.
    const res2 = await fetch(`http://127.0.0.1:${port}/PLANTEDCODE123/08030000000`);
    assert.equal(res2.status, 404);
    await res2.text();
    await new Promise((resolve) => setTimeout(resolve, 50));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
  assert.equal(records.length, 2);
  assertNoPlanted(records);
  assert.equal(records[0].route, '/health');
  assert.equal(records[0].status, 200);
  assert.equal(records[0].service, 'backend');
  assert.equal(records[1].route, 'unmatched');
  for (const record of records) {
    for (const key of Object.keys(record)) {
      assert.ok(LOG_ALLOWLIST.includes(key) || key === 'droppedFields', `unexpected key ${key}`);
    }
  }
});

test('Q79 a throwing log sink never breaks a backend request', async () => {
  const server = createApp({ env: {}, log: () => { throw new Error('planted-error-secret-xyz'); } });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/health`);
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.ok, true);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test('Q79 root route label survives the allowlist and the request path', async () => {
  const direct = allowlistLog({ route: '/', status: 200 });
  assert.equal(direct.route, '/');
  assert.deepEqual(direct.droppedFields, []);
  const records = [];
  const server = createApp({ env: {}, log: (record) => records.push(record) });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/`);
    assert.equal(res.status, 200);
    await res.text();
    await new Promise((resolve) => setTimeout(resolve, 50));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
  assert.equal(records.length, 1);
  assert.equal(records[0].route, '/');
  assert.equal(records[0].status, 200);
  assert.ok(!records[0].droppedFields.includes('route'));
});
