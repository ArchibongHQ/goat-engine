import { test } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { verifyWebhookEvent } from '../packages/payments/src/index.js';
import { codeownersMissing, unpinnedActions, prBodyProblems, baselineProblems } from '../../scripts/ci-gates.mjs';

test('Q58 webhook: raw body hash, timestamp window, constant-time compare, redacted replay', () => {
  const raw = JSON.stringify({ event: 'charge.success', data: { reference: 'REDACTED', amount: 189900, customer: { email: 'REDACTED' } } });
  const key1 = 'ci-replay-key';
  const sig = crypto.createHmac('sha512', key1).update(raw).digest('hex');
  const now = 1_800_000_000;
  const ok = verifyWebhookEvent({ rawBody: raw, signature: sig, secret: key1, timestamp: now - 60, now });
  assert.equal(ok.ok, true);
  assert.equal(ok.bodyHash, crypto.createHash('sha256').update(raw).digest('hex'));
  assert.equal(verifyWebhookEvent({ rawBody: raw + 'x', signature: sig, secret: key1, timestamp: now, now }).ok, false);
  assert.equal(verifyWebhookEvent({ rawBody: raw, signature: sig, secret: key1, timestamp: now - 3600, now }).reason, 'stale_timestamp');
  assert.equal(verifyWebhookEvent({ rawBody: raw, signature: '00', secret: key1, timestamp: now, now }).ok, false);
});

test('Q57 CODEOWNERS covers crown-jewel paths', () => {
  assert.deepEqual(codeownersMissing('app/auth/ @ArchibongHQ\n'), [
    'app/db/', 'app/payments/', 'app/packages/payments/', 'app/backend/platform/',
    'app/bundle-bridge/', '.github/workflows/', '.github/CODEOWNERS',
  ]);
});

test('Q71 actions pinned by full SHA', () => {
  assert.deepEqual(unpinnedActions('- uses: actions/checkout@v4\n- uses: actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020 # v4\n'), ['actions/checkout@v4']);
});

test('Q100 PR body needs every Ready and Done box ticked', () => {
  const ready = '## Definition of Ready\n- [x] Outcome named\n';
  const done = '## Definition of Done\n- [x] Tests pass\n- [X] Rollback named\n';
  assert.deepEqual(prBodyProblems(ready + done), []);
  assert.ok(prBodyProblems('## Definition of Ready\n- [ ] Outcome named\n' + done).length > 0);
  assert.ok(prBodyProblems(done).length > 0);
  assert.ok(prBodyProblems(ready + '## Definition of Done\n- [ ] Tests pass\n').length > 0);
  assert.ok(prBodyProblems('no checklist here').length > 0);
});

test('Q104 baseline entries need owner and date', () => {
  assert.deepEqual(baselineProblems({ owner: 'A', recorded: '2026-12-18', knownFailures: [] }), []);
  assert.ok(baselineProblems({ knownFailures: [{ test: 'x' }] }).length >= 2);
});
