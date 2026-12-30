// Q78 trace and reference ID producer wired into the backend request
// path. Planted values are fake shapes only. No real secret appears here.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from './server.mjs';

const PLANTED = 'planted-secret-shaped-xyz';
const HEX32 = /^[0-9a-f]{32}$/;
// Q92 reference slot shape from the ER caller: 3 to 32 letters, digits
// or hyphens. A 32-hex trace ID must fit it unchanged.
const Q92_SLOT = /^[A-Za-z0-9-]{3,32}$/;

async function withServer(fn) {
  const records = [];
  const server = createApp({ env: {}, log: (record) => records.push(record) });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    await fn(server.address().port, records);
    await new Promise((resolve) => setTimeout(resolve, 50));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
  return records;
}

test('Q78 malformed traceparent with planted secret gets a fresh reference matching the log', async () => {
  let body;
  let headerRef;
  const records = await withServer(async (port) => {
    const res = await fetch(`http://127.0.0.1:${port}/no-such-route`, {
      headers: {
        traceparent: `00-${PLANTED}-00f067aa0ba902b7-01`,
        authorization: `Bearer ${PLANTED}`,
      },
    });
    assert.equal(res.status, 404);
    headerRef = res.headers.get('x-reference-id');
    body = await res.json();
  });
  assert.match(body.referenceId ?? '', HEX32, 'error reference is 32 hex');
  assert.match(body.referenceId, Q92_SLOT, 'reference fits the Q92 slot');
  assert.equal(headerRef, body.referenceId, 'header and body reference match');
  assert.equal(records.length, 1);
  assert.equal(records[0].traceId, body.referenceId, 'log traceId matches the user reference');
  assert.ok(!JSON.stringify(body).includes(PLANTED), 'planted value in response body');
  assert.ok(!(headerRef ?? '').includes(PLANTED), 'planted value in response header');
  assert.ok(!JSON.stringify(records).includes(PLANTED), 'planted value in log record');
});

test('Q78 valid traceparent is accepted and its trace ID becomes the reference', async () => {
  const traceId = '4bf92f3577b34da6a3ce929d0e0e4736';
  let body;
  const records = await withServer(async (port) => {
    const res = await fetch(`http://127.0.0.1:${port}/no-such-route`, {
      headers: { traceparent: `00-${traceId}-00f067aa0ba902b7-01` },
    });
    assert.equal(res.status, 404);
    body = await res.json();
  });
  assert.equal(body.referenceId, traceId);
  assert.equal(records[0].traceId, traceId);
});

test('Q78 missing or all-zero traceparent mints a fresh ID each request', async () => {
  const refs = [];
  const records = await withServer(async (port) => {
    for (const headers of [{}, { traceparent: `00-${'0'.repeat(32)}-${'0'.repeat(16)}-01` }]) {
      const res = await fetch(`http://127.0.0.1:${port}/no-such-route`, { headers });
      refs.push((await res.json()).referenceId);
    }
  });
  for (const ref of refs) assert.match(ref ?? '', HEX32);
  assert.notEqual(refs[0], refs[1], 'each request gets a fresh ID');
  assert.deepEqual(records.map((r) => r.traceId), refs, 'log matches each reference');
});
