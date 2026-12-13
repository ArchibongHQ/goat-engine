import { test } from 'node:test';
import assert from 'node:assert/strict';
import { redact, createObservability } from '../src/index.js';

test('redact scrubs secrets, PII, emails, card digits, nested', () => {
  const out = redact({ apiKey: 'x', email: 'a@b.com', note: 'mail a@b.com card 4111111111111111', nested: { password: 'p', tier: 'jjc' }, list: [{ token: 't' }] });
  assert.equal(out.apiKey, '[redacted]'); assert.equal(out.email, '[redacted]');
  assert.ok(!out.note.includes('a@b.com') && !out.note.includes('4111'));
  assert.equal(out.nested.password, '[redacted]'); assert.equal(out.nested.tier, 'jjc');
  assert.equal(out.list[0].token, '[redacted]');
});
test('no env: both off, capture is null, no transport call', () => {
  let calls = 0; const o = createObservability({ transport: () => calls++ });
  assert.deepEqual(o.enabled, { sentry: false, posthog: false });
  assert.equal(o.captureError(new Error('boom')), null);
  assert.equal(o.captureEvent('board_viewed'), null); assert.equal(calls, 0);
});
test('sentry stub sends redacted error only via injected transport', () => {
  const sent = []; const o = createObservability({ env: { SENTRY_DSN: 'https://example.invalid/1' }, transport: (k, p) => sent.push([k, p]) });
  const r = o.captureError(new Error('fail a@b.com'), { user_id: 42, tier: 'odogwu' });
  assert.equal(sent.length, 1); assert.equal(sent[0][0], 'sentry');
  assert.ok(!JSON.stringify(r).includes('a@b.com')); assert.equal(r.context.user_id, '[redacted]'); assert.equal(r.context.tier, 'odogwu');
});
test('posthog consent-gated and event names validated', () => {
  const env = { NEXT_PUBLIC_POSTHOG_KEY: 'phc_test' };
  assert.equal(createObservability({ env }).captureEvent('board_viewed'), null);
  const o = createObservability({ env, consent: true });
  assert.deepEqual(o.captureEvent('board_viewed', { tier: 'jjc' }), { event: 'board_viewed', properties: { tier: 'jjc' } });
  assert.throws(() => o.captureEvent('Bad Event!'), TypeError);
});
