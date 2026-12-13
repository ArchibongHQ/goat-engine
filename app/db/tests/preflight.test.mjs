import { test } from 'node:test';
import assert from 'node:assert/strict';
import { preflight } from '../src/preflight.mjs';

const good = 'postgresql://user:secret@ep-example-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require';

test('absent DATABASE_URL fails closed, no network', () => {
  assert.deepEqual(preflight({}), { ok: false, reason: 'missing_database_url' });
});
test('valid Frankfurt pooled string passes, secret never echoed', () => {
  const r = preflight({ DATABASE_URL: good });
  assert.equal(r.ok, true);
  assert.equal(r.pooled, true);
  assert.ok(!JSON.stringify(r).includes('secret'));
});
test('non-Frankfurt host rejected', () => {
  const r = preflight({ DATABASE_URL: good.replace('eu-central-1', 'us-east-2') });
  assert.deepEqual(r, { ok: false, reason: 'wrong_region' });
});
test('missing sslmode=require rejected', () => {
  const r = preflight({ DATABASE_URL: good.replace('?sslmode=require', '') });
  assert.deepEqual(r, { ok: false, reason: 'ssl_required' });
});
test('malformed string rejected without echo', () => {
  const r = preflight({ DATABASE_URL: 'not-a-url-secret' });
  assert.equal(r.ok, false);
  assert.ok(!JSON.stringify(r).includes('secret'));
});
