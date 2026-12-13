// Reviewer adversarial tests (independent pass). Spec under test:
// odogwu instant, obong-owo 4h, jjc 24h; instant ack for all tiers;
// drafter drafts / owner approves+sends; legal mailbox owner-only;
// no live sending (queued-not-sent only).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SupportQueue, TIER_WINDOWS, acknowledgementFor } from '../src/support.js';

const T0 = Date.parse('2026-12-13T14:00:00Z');
const H = 3600e3;
const mk = () => {
  let now = T0;
  const q = new SupportQueue({ now: () => now });
  return { q, setNow: (v) => { now = v; } };
};
const submit = (q, tier = 'jjc', extra = {}) =>
  q.submit({ tier, channel: 'email', mailbox: 'support', subject: 'Help', body: 'Question', contactRef: 'user-1', ...extra });
const drafted = (q, tier = 'jjc', extra = {}) => {
  const t = submit(q, tier, extra);
  q.draft(t.id, 'Draft reply', { role: 'drafter' });
  return t;
};

// ---------- Bypassing owner approval ----------

test('reviewer: role spoof variants cannot draft, approve, or reject', () => {
  const { q } = mk();
  const t = submit(q);
  for (const role of ['Drafter', ' drafter', 'drafter ', ['drafter'], null, undefined, {}, 1]) {
    assert.throws(() => q.draft(t.id, 'x', { role }), /drafter/i, `draft role=${String(role)}`);
  }
  assert.equal(q.get(t.id).status, 'awaiting-draft');
  q.draft(t.id, 'Draft reply', { role: 'drafter' });
  for (const role of ['Owner', ' owner', 'owner ', ['owner'], null, undefined, {}, 'drafter', 'admin']) {
    assert.throws(() => q.approve(t.id, { role }), /owner/i, `approve role=${String(role)}`);
    assert.throws(() => q.reject(t.id, { role }), /owner/i, `reject role=${String(role)}`);
  }
  assert.equal(q.get(t.id).status, 'awaiting-approval');
  // Separation of duties the other way: owner may not draft a support ticket.
  const t2 = submit(q);
  assert.throws(() => q.draft(t2.id, 'x', { role: 'owner' }), /drafter/i);
});

test('reviewer: queueOutbound blocked before draft, after draft, and after rejection', () => {
  const { q } = mk();
  const t = submit(q);
  assert.throws(() => q.queueOutbound(t.id), /approv/i);
  q.draft(t.id, 'Draft reply', { role: 'drafter' });
  assert.throws(() => q.queueOutbound(t.id), /approv/i);
  q.reject(t.id, { role: 'owner', note: 'no' });
  assert.throws(() => q.queueOutbound(t.id), /approv/i);
  assert.equal(q.get(t.id).status, 'awaiting-draft');
});

test('reviewer: queueOutbound (the send step) requires the owner role', () => {
  const { q } = mk();
  const t = drafted(q);
  q.approve(t.id, { role: 'owner' });
  assert.throws(() => q.queueOutbound(t.id, { role: 'drafter' }), /owner/i);
  assert.throws(() => q.queueOutbound(t.id), /owner/i);
  assert.equal(q.get(t.id).status, 'approved');
});

test('reviewer: mutating the returned ticket cannot forge approval', () => {
  const { q } = mk();
  const t = submit(q);
  t.status = 'approved';
  t.draft = 'forged reply';
  assert.throws(() => q.queueOutbound(t.id), /approv/i);
  assert.notEqual(q.get(t.id).status, 'queued-not-sent');
});

test('reviewer: mutating get()/pending() results cannot alter tier, dueAt, or status', () => {
  const { q } = mk();
  const t = submit(q, 'jjc');
  const viaPending = q.pending()[0];
  viaPending.tier = 'odogwu';
  viaPending.dueAt = 0;
  q.get(t.id).status = 'approved';
  const after = q.get(t.id);
  assert.equal(after.tier, 'jjc');
  assert.equal(after.dueAt, T0 + 24 * H);
  assert.equal(after.status, 'awaiting-draft');
});

test('reviewer: extra submit fields cannot preset id, status, ownerOnly, or dueAt', () => {
  const { q } = mk();
  const t = submit(q, 'jjc', { id: 'sup-999', status: 'approved', ownerOnly: true, dueAt: 0, draft: 'x' });
  assert.equal(t.id, 'sup-1');
  assert.equal(t.status, 'awaiting-draft');
  assert.equal(t.ownerOnly, false);
  assert.equal(t.dueAt, T0 + 24 * H);
  assert.equal(t.draft, null);
});

test('reviewer: double-approve, double-queue, approve/reject after queue all throw', () => {
  const { q } = mk();
  const t = drafted(q);
  q.approve(t.id, { role: 'owner' });
  assert.throws(() => q.approve(t.id, { role: 'owner' }), /draft|approval/i);
  assert.throws(() => q.reject(t.id, { role: 'owner' }), /draft|approval/i);
  const out = q.queueOutbound(t.id, { role: 'owner' });
  assert.equal(out.sent, false);
  assert.throws(() => q.queueOutbound(t.id, { role: 'owner' }), /approv/i);
  assert.throws(() => q.approve(t.id, { role: 'owner' }), /draft|approval/i);
  assert.throws(() => q.reject(t.id, { role: 'owner' }), /draft|approval/i);
  assert.equal(q.get(t.id).status, 'queued-not-sent');
});

test('reviewer: drafter cannot overwrite a draft already awaiting owner approval', () => {
  const { q } = mk();
  const t = drafted(q);
  assert.throws(() => q.draft(t.id, 'swapped-in reply', { role: 'drafter' }), /awaiting|approval|status/i);
  assert.equal(q.get(t.id).draft, 'Draft reply');
});

test('reviewer: drafter cannot re-draft after approval or after queueing', () => {
  const { q } = mk();
  const t = drafted(q);
  q.approve(t.id, { role: 'owner' });
  assert.throws(() => q.draft(t.id, 'post-approval edit', { role: 'drafter' }), /awaiting|approved|status/i);
  assert.equal(q.get(t.id).status, 'approved');
  assert.equal(q.get(t.id).draft, 'Draft reply');
});

test('reviewer: failed draft/approve/queue attempts leave status and audit unchanged', () => {
  const { q } = mk();
  const t = submit(q);
  const auditBefore = q.auditLog().length;
  assert.throws(() => q.approve(t.id, { role: 'owner' }));
  assert.throws(() => q.draft(t.id, '   ', { role: 'drafter' }));
  assert.throws(() => q.queueOutbound(t.id));
  assert.equal(q.get(t.id).status, 'awaiting-draft');
  assert.equal(q.get(t.id).draft, null);
  assert.equal(q.auditLog().length, auditBefore);
});

// ---------- Legal mailbox ----------

test('reviewer: legal drafting blocked for every role; mailbox case variants fail closed', () => {
  const { q } = mk();
  const t = submit(q, 'jjc', { mailbox: 'legal' });
  for (const role of ['drafter', 'owner', undefined, 'admin']) {
    assert.throws(() => q.draft(t.id, 'x', { role }), /owner-only/i, `role=${String(role)}`);
  }
  for (const mailbox of ['LEGAL', 'Legal', ' legal', 'legal ', 'legal\0']) {
    assert.throws(() => submit(q, 'jjc', { mailbox }), /mailbox/i, `mailbox=${JSON.stringify(mailbox)}`);
  }
});

test('reviewer: legal ticket is not exposed in the drafter pending queue', () => {
  const { q } = mk();
  const legal = submit(q, 'odogwu', { mailbox: 'legal', body: 'privileged-legal-body' });
  submit(q, 'jjc');
  const pending = q.pending();
  assert.ok(!pending.some((t) => t.id === legal.id), 'legal ticket must not appear in pending()');
  assert.doesNotMatch(JSON.stringify(pending), /privileged-legal-body/);
});

test('reviewer: mutating ownerOnly cannot enable legal drafting', () => {
  const { q } = mk();
  const t = submit(q, 'jjc', { mailbox: 'legal' });
  t.ownerOnly = false;
  q.get(t.id).ownerOnly = false;
  assert.throws(() => q.draft(t.id, 'legal draft', { role: 'drafter' }), /owner-only/i);
});

test('reviewer: legal ticket cannot be approved or queued without a draft', () => {
  const { q } = mk();
  const t = submit(q, 'odogwu', { mailbox: 'legal' });
  assert.throws(() => q.approve(t.id, { role: 'owner' }), /draft|approval/i);
  assert.throws(() => q.queueOutbound(t.id, { role: 'owner' }), /approv/i);
});

// ---------- Tier windows / edges / breach ----------

test('reviewer: breach boundary is exact at dueAt for 4h and 24h tiers', () => {
  const { q } = mk();
  const a = submit(q, 'obong-owo');
  const b = submit(q, 'jjc');
  assert.deepEqual(q.breached(T0 + 4 * H - 1).map((t) => t.id), []);
  assert.deepEqual(q.breached(T0 + 4 * H).map((t) => t.id), []);
  assert.deepEqual(q.breached(T0 + 4 * H + 1).map((t) => t.id), [a.id]);
  assert.deepEqual(q.breached(T0 + 24 * H).map((t) => t.id), [a.id]);
  assert.deepEqual(q.breached(T0 + 24 * H + 1).map((t) => t.id), [a.id, b.id]);
});

test('reviewer: odogwu dueAt is creation time and breaches 1ms later', () => {
  const { q } = mk();
  const t = submit(q, 'odogwu');
  assert.equal(t.dueAt, T0);
  assert.deepEqual(q.breached(T0 + 1).map((x) => x.id), [t.id]);
});

test('reviewer: approved / queued-not-sent past due is still breached (nothing was sent)', () => {
  const { q } = mk();
  const t = drafted(q, 'obong-owo');
  q.approve(t.id, { role: 'owner' });
  assert.deepEqual(q.breached(T0 + 5 * H).map((x) => x.id), [t.id], 'approved but unsent');
  q.queueOutbound(t.id, { role: 'owner' });
  assert.equal(q.get(t.id).status, 'queued-not-sent');
  assert.deepEqual(q.breached(T0 + 5 * H).map((x) => x.id), [t.id], 'queued-not-sent is not a response');
});

test('reviewer: prototype-chain tier names are rejected, not resolved', () => {
  const { q } = mk();
  for (const tier of ['__proto__', 'constructor', 'toString', 'hasOwnProperty', 'valueOf']) {
    assert.throws(() => acknowledgementFor(tier), /tier/i, `ack tier=${tier}`);
    assert.throws(() => submit(q, tier), /tier/i, `submit tier=${tier}`);
  }
});

test('reviewer: non-string tier (array / toString object) is rejected', () => {
  const { q } = mk();
  assert.throws(() => submit(q, ['jjc']), /tier/i);
  assert.throws(() => submit(q, { toString: () => 'jjc' }), /tier/i);
  assert.throws(() => acknowledgementFor(['odogwu']), /tier/i);
});

test('reviewer: unknown tier case/whitespace/type variants rejected in ack and submit', () => {
  const { q } = mk();
  for (const tier of ['JJC', 'Jjc', ' jjc', 'jjc ', 'obong_owo', 'free', '', null, undefined, 0, true]) {
    assert.throws(() => acknowledgementFor(tier), /tier/i, `ack tier=${String(tier)}`);
    // Direct submit: the helper's default tier would mask `undefined`.
    assert.throws(
      () => q.submit({ tier, body: 'Question', contactRef: 'user-1' }),
      /tier/i, `submit tier=${String(tier)}`);
  }
});

test('reviewer: TIER_WINDOWS cannot be mutated to widen a window', () => {
  try { TIER_WINDOWS.jjc.windowMs = 0; } catch { /* frozen: strict-mode throw is fine */ }
  try { TIER_WINDOWS.odogwu = { windowMs: 99 * H, priority: 9, label: 'never' }; } catch { /* ditto */ }
  assert.equal(TIER_WINDOWS.jjc.windowMs, 24 * H);
  assert.equal(TIER_WINDOWS.odogwu.windowMs, 0);
  const { q } = mk();
  assert.equal(submit(q, 'jjc').dueAt, T0 + 24 * H);
});

test('reviewer: body length boundary 20000 accepted, 20001 rejected', () => {
  const { q } = mk();
  assert.equal(submit(q, 'jjc', { body: 'x'.repeat(20000) }).status, 'awaiting-draft');
  assert.throws(() => submit(q, 'jjc', { body: 'x'.repeat(20001) }), /body/i);
});

// ---------- Queue ordering ties ----------

test('reviewer: FIFO within tier at identical timestamps holds past 9 tickets', () => {
  const { q } = mk();
  const ids = [];
  for (let i = 0; i < 12; i++) ids.push(submit(q, 'jjc').id);
  assert.deepEqual(q.pending().map((t) => t.id), ids);
});

test('reviewer: priority order at identical timestamps across all tiers', () => {
  const { q } = mk();
  const free = submit(q, 'free-trial');
  const jjc = submit(q, 'jjc');
  const obong = submit(q, 'obong-owo');
  const odogwu = submit(q, 'odogwu');
  assert.deepEqual(q.pending().map((t) => t.id), [odogwu.id, obong.id, jjc.id, free.id]);
});

test('reviewer: tier priority beats age; FIFO within tier across timestamps', () => {
  const { q, setNow } = mk();
  const oldJjc = submit(q, 'jjc');
  setNow(T0 + 10 * H);
  const newOdogwu = submit(q, 'odogwu');
  const laterJjc = submit(q, 'jjc');
  assert.deepEqual(q.pending().map((t) => t.id), [newOdogwu.id, oldJjc.id, laterJjc.id]);
  // Repeated pending() calls are stable and do not reorder internal state.
  assert.deepEqual(q.pending().map((t) => t.id), q.pending().map((t) => t.id));
});

test('reviewer: approved ticket stays pending until it is queued (owner still has an action)', () => {
  const { q } = mk();
  const t = drafted(q);
  q.approve(t.id, { role: 'owner' });
  assert.ok(q.pending().some((x) => x.id === t.id), 'approved-but-unqueued ticket vanished from pending()');
});

// ---------- Unknown ticket / mailbox ----------

test('reviewer: every operation on an unknown ticket throws and logs nothing', () => {
  const { q } = mk();
  for (const id of ['sup-999', '', null, undefined, 42, '__proto__']) {
    assert.throws(() => q.get(id), /unknown ticket/i, `get ${String(id)}`);
    assert.throws(() => q.draft(id, 'x', { role: 'drafter' }), /unknown ticket/i, `draft ${String(id)}`);
    assert.throws(() => q.approve(id, { role: 'owner' }), /unknown ticket/i, `approve ${String(id)}`);
    assert.throws(() => q.reject(id, { role: 'owner' }), /unknown ticket/i, `reject ${String(id)}`);
    assert.throws(() => q.queueOutbound(id, { role: 'owner' }), /unknown ticket/i, `queue ${String(id)}`);
  }
  assert.deepEqual(q.auditLog(), []);
  assert.deepEqual(q.pending(), []);
});

test('reviewer: unknown mailbox types rejected; known mailboxes accepted', () => {
  const { q } = mk();
  for (const mailbox of ['sales', '', null, 0, ['support'], { toString: () => 'support' }]) {
    assert.throws(() => submit(q, 'jjc', { mailbox }), /mailbox/i, `mailbox=${String(mailbox)}`);
  }
  for (const mailbox of ['support', 'privacy', 'legal']) {
    assert.equal(submit(q, 'jjc', { mailbox }).mailbox, mailbox);
  }
});

test('reviewer: failed submits do not consume ticket ids', () => {
  const { q } = mk();
  assert.throws(() => submit(q, 'platinum'));
  assert.throws(() => submit(q, 'jjc', { mailbox: 'sales' }));
  assert.throws(() => submit(q, 'jjc', { body: '' }));
  assert.equal(submit(q, 'jjc').id, 'sup-1');
});

// ---------- Acknowledgement wording honesty ----------

test('reviewer: ack is receipt-only for every tier, no guarantee/resolution/sent claim', () => {
  const windows = { odogwu: /instant/i, 'obong-owo': /4 hours/, jjc: /24 hours/, 'free-trial': /24 hours/ };
  for (const [tier, windowRe] of Object.entries(windows)) {
    const ack = acknowledgementFor(tier);
    assert.equal(ack.instant, true, tier);
    assert.match(ack.message, /received/i, tier);
    assert.match(ack.message, /receipt only/i, tier);
    assert.match(ack.message, windowRe, tier);
    assert.doesNotMatch(ack.message, /guarantee|resolved|resolution|has been sent|reply sent|we have replied/i, tier);
  }
  assert.doesNotMatch(acknowledgementFor('free-trial').message, /instant response/i);
});

test('reviewer: odogwu ack states an instant response clearly, not a resolution', () => {
  const ack = acknowledgementFor('odogwu');
  assert.match(ack.message, /respond (instantly|immediately)/i);
  assert.doesNotMatch(ack.message, /respond instant response/i);
});

test('reviewer: legal ack does not promise a support-team response window', () => {
  const { q } = mk();
  const t = submit(q, 'jjc', { mailbox: 'legal' });
  assert.doesNotMatch(t.acknowledgement.message, /support team/i);
  assert.match(t.acknowledgement.message, /receipt only/i);
});

test('reviewer: ack never interpolates subject, body, or contactRef', () => {
  const { q } = mk();
  const t = submit(q, 'obong-owo', {
    subject: 'SECRET-SUBJECT', body: 'SECRET-BODY {{7*7}}', contactRef: 'SECRET-CONTACT',
  });
  assert.doesNotMatch(t.acknowledgement.message, /SECRET|49/);
  assert.equal(Object.isFrozen(t.acknowledgement), true);
});

test('reviewer: audit log contains no subject/body/draft/note/contact content', () => {
  const { q } = mk();
  const t = submit(q, 'odogwu', { subject: 'SECRET-SUBJECT', body: 'SECRET-BODY', contactRef: 'SECRET-CONTACT' });
  q.draft(t.id, 'SECRET-DRAFT', { role: 'drafter' });
  q.reject(t.id, { role: 'owner', note: 'SECRET-NOTE' });
  q.draft(t.id, 'SECRET-DRAFT-2', { role: 'drafter' });
  q.approve(t.id, { role: 'owner' });
  q.queueOutbound(t.id, { role: 'owner' });
  const log = q.auditLog();
  assert.doesNotMatch(JSON.stringify(log), /SECRET/);
  assert.deepEqual(log.map((e) => e.event),
    ['submitted', 'acknowledged', 'drafted', 'rejected', 'drafted', 'approved', 'queued-not-sent']);
  // Returned log is a copy with frozen entries: tampering does not rewrite history.
  log.length = 0;
  assert.equal(q.auditLog().length, 7);
  assert.equal(Object.isFrozen(q.auditLog()[0]), true);
});
