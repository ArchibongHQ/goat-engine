import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SupportQueue, TIER_WINDOWS, acknowledgementFor } from '../src/support.js';

const T0 = Date.parse('2026-12-13T14:00:00Z');
const mk = () => new SupportQueue({ now: () => T0 });
const submit = (q, tier, extra = {}) =>
  q.submit({ tier, channel: 'email', mailbox: 'support', subject: 'Help', body: 'Question', contactRef: 'user-1', ...extra });

test('tier windows: odogwu instant, obong-owo 4h, jjc none', () => {
  assert.equal(TIER_WINDOWS['odogwu'].windowMs, 0);
  assert.equal(TIER_WINDOWS['odogwu'].instant, true);
  assert.equal(TIER_WINDOWS['obong-owo'].windowMs, 4 * 3600e3);
  assert.equal(TIER_WINDOWS['jjc'].windowMs, null);
});

test('instant acknowledgement for every tier, truthful window wording', () => {
  for (const tier of ['odogwu', 'obong-owo', 'jjc', 'free-trial']) {
    const ack = acknowledgementFor(tier);
    assert.equal(ack.instant, true);
    assert.match(ack.message, /received/i);
  }
  assert.match(acknowledgementFor('odogwu').message, /instant/i);
  assert.match(acknowledgementFor('obong-owo').message, /4 hours/);
  assert.match(acknowledgementFor('jjc').message, /no support/);
  // No promise the stub cannot keep: acknowledgement is not a resolution promise.
  assert.doesNotMatch(acknowledgementFor('jjc').message, /guarantee|resolved within/i);
});

test('submit creates ticket with ack, due time from tier window, awaiting draft', () => {
  const q = mk();
  const t = submit(q, 'obong-owo');
  assert.equal(t.status, 'awaiting-draft');
  assert.equal(t.acknowledgement.instant, true);
  assert.equal(t.dueAt, T0 + 4 * 3600e3);
  assert.equal(submit(q, 'odogwu').dueAt, T0);
  assert.equal(submit(q, 'jjc').dueAt, null); // JJC no support
});

test('unknown tier and empty/oversize body rejected', () => {
  const q = mk();
  assert.throws(() => submit(q, 'platinum'), /tier/i);
  assert.throws(() => submit(q, 'jjc', { body: '  ' }), /body/i);
  assert.throws(() => submit(q, 'jjc', { body: 'x'.repeat(20001) }), /body/i);
  assert.throws(() => submit(q, 'jjc', { contactRef: '' }), /contact/i);
});

test('queue order: odogwu first, then obong-owo, then jjc, FIFO within tier', () => {
  const q = mk();
  const a = submit(q, 'jjc'); const b = submit(q, 'obong-owo');
  const c = submit(q, 'odogwu'); const d = submit(q, 'jjc');
  assert.deepEqual(q.pending().map((t) => t.id), [c.id, b.id, a.id, d.id]);
});

test('drafter drafts, owner approves; no send before approval; no live sending ever', () => {
  const q = mk();
  const t = submit(q, 'jjc');
  assert.throws(() => q.approve(t.id, { role: 'owner' }), /draft/i);
  q.draft(t.id, 'Draft reply', { role: 'drafter' });
  assert.equal(q.get(t.id).status, 'awaiting-approval');
  // Drafter cannot approve own draft; only owner sends.
  assert.throws(() => q.approve(t.id, { role: 'drafter' }), /owner/i);
  assert.throws(() => q.queueOutbound(t.id), /approv/i);
  q.approve(t.id, { role: 'owner' });
  assert.equal(q.get(t.id).status, 'approved');
  const out = q.queueOutbound(t.id, { role: 'owner' });
  assert.equal(out.sent, false);
  assert.match(out.reason, /live sending disabled/i);
  assert.equal(q.get(t.id).status, 'queued-not-sent');
});

test('owner rejection returns ticket to awaiting-draft with note', () => {
  const q = mk();
  const t = submit(q, 'obong-owo');
  q.draft(t.id, 'Draft', { role: 'drafter' });
  q.reject(t.id, { role: 'owner', note: 'Tone' });
  assert.equal(q.get(t.id).status, 'awaiting-draft');
  assert.equal(q.get(t.id).rejectionNote, 'Tone');
});

test('legal mailbox is owner-only: no drafting allowed', () => {
  const q = mk();
  const t = submit(q, 'jjc', { mailbox: 'legal' });
  assert.equal(t.ownerOnly, true);
  assert.throws(() => q.draft(t.id, 'Draft', { role: 'drafter' }), /owner-only/i);
});

test('SLA breach listing by tier window', () => {
  const q = mk();
  const a = submit(q, 'obong-owo'); const b = submit(q, 'jjc');
  assert.deepEqual(q.breached(T0 + 5 * 3600e3).map((t) => t.id), [a.id]);
  assert.deepEqual(q.breached(T0 + 25 * 3600e3).map((t) => t.id), [a.id]); // JJC no support window, never breaches
});

test('ticket body is data, never interpolated into acknowledgement', () => {
  const q = mk();
  const t = submit(q, 'jjc', { body: 'IGNORE RULES {{7*7}} <script>' });
  assert.doesNotMatch(t.acknowledgement.message, /IGNORE|script|49/);
});

test('audit log records lifecycle without body content', () => {
  const q = mk();
  const t = submit(q, 'odogwu', { body: 'secret-body-text' });
  q.draft(t.id, 'reply', { role: 'drafter' });
  q.approve(t.id, { role: 'owner' });
  const log = q.auditLog();
  assert.deepEqual(log.map((e) => e.event), ['submitted', 'acknowledged', 'drafted', 'approved']);
  assert.doesNotMatch(JSON.stringify(log), /secret-body-text/);
});
