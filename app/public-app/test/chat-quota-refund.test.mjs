// Chat quota refund proof (DU spec, 19 Dec 2026). Charge stays at
// enqueue. A terminal failure with no usable answer returns the
// unit exactly once as an append-only ledger reversal. No network,
// no live vendor: the AI adapter is injected.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createChatTelegram } from '../chat-telegram.mjs';

function svc({ tier = 'odogwu', ai, start = '2026-12-16T12:00:00Z' } = {}) {
  let t = Date.parse(start);
  const db = {
    data: { users: [{ id: 'u1', email: 'u1@example.com' }] },
    audit() {}, save() {},
  };
  const service = createChatTelegram({
    db,
    payments: { entitlementFor: () => ({ tier }) },
    vendors: { ai: { chat: ai }, errors: { capture: async () => {} } },
    now: () => t,
  });
  return { db, service, advance: (ms) => { t += ms; } };
}
const refunds = (db) => (db.data.quotaLedger || []).filter((e) => e.kind === 'chat_query_refund');
const charges = (db) => (db.data.quotaLedger || []).filter((e) => e.kind === 'chat_query');

test('vendor error after charge refunds once, balance restored, ledger clean', async () => {
  const { db, service } = svc({
    ai: async () => ({ mode: 'vendor-error', provider: 'gemini', model: 'gemini-helium', status: 503, error: 'vendor_http_503', reply: null }),
  });
  const r = await service.submitChat({ userId: 'u1', message: 'private prompt text' });
  assert.equal(r.aiMode, 'vendor-error');
  assert.equal(r.quota.queries.used, 0);
  assert.equal(r.quotaRefund.refunded, true);
  assert.equal(r.quotaRefund.reason, 'vendor_error');
  assert.equal(charges(db).length, 1);
  assert.equal(charges(db)[0].delta, -1);
  assert.equal(refunds(db).length, 1);
  assert.equal(refunds(db)[0].delta, 1);
  assert.equal(refunds(db)[0].reason, 'vendor_error');
  assert.equal(refunds(db)[0].chargeKey, charges(db)[0].idempotencyKey);
  assert.doesNotMatch(JSON.stringify(db.data.quotaLedger), /private prompt text/);
  await service.processDue();
  service.reconcileQuotaRefunds();
  assert.equal(refunds(db).length, 1, 'replay and reconciler refund nothing twice');
});

test('vendor throw refunds once; fallback success and placeholder settle', async () => {
  const boom = svc({ ai: async () => { throw new Error('vendor_http_500'); } });
  const r1 = await boom.service.submitChat({ userId: 'u1', message: 'q' });
  assert.equal(r1.quota.queries.used, 0);
  assert.equal(refunds(boom.db).length, 1);

  const fb = svc({ ai: async () => ({ mode: 'vendor', provider: 'gemini', model: 'gemini-3.5-flash-lite', fallback: true, reply: 'fallback answer' }) });
  const r2 = await fb.service.submitChat({ userId: 'u1', message: 'q' });
  assert.equal(r2.reply, 'fallback answer');
  assert.equal(r2.quota.queries.used, 1);
  assert.equal(refunds(fb.db).length, 0);

  const ph = svc({ ai: async () => ({ mode: 'local-placeholder', provider: null, reply: null }) });
  const r3 = await ph.service.submitChat({ userId: 'u1', message: 'q' });
  assert.match(r3.reply, /Local placeholder/);
  assert.equal(r3.quota.queries.used, 1);
  assert.equal(refunds(ph.db).length, 0);
});

test('empty vendor answer refunds as empty_answer', async () => {
  const { db, service } = svc({ ai: async () => ({ mode: 'vendor', provider: 'gemini', reply: '  ' }) });
  const r = await service.submitChat({ userId: 'u1', message: 'q' });
  assert.equal(r.quota.queries.used, 0);
  assert.equal(refunds(db)[0].reason, 'empty_answer');
  assert.doesNotMatch(String(r.reply), /Local placeholder/);
});

test('cancelled after queueing refunds as surface_stopped, exactly once', async () => {
  const { db, service, advance } = svc({ tier: 'jjc', ai: async () => ({ mode: 'vendor', reply: 'late' }) });
  const q = await service.submitChat({ userId: 'u1', message: 'q' });
  assert.equal(q.status, 'queued');
  assert.equal(q.quota.queries.used, 1);
  db.data.users[0].excluded = true;
  advance(61000);
  await service.processDue();
  service.reconcileQuotaRefunds();
  assert.equal(refunds(db).length, 1);
  assert.equal(refunds(db)[0].reason, 'surface_stopped');
  assert.equal(service.quotaView('u1', 'jjc').queries.used, 0);
});

test('quota exhausted charges nothing and appends no ledger event', async () => {
  const { db, service } = svc({ ai: async () => ({ mode: 'vendor', reply: 'x' }) });
  db.data.usage.push({ userId: 'u1', day: '2026-12-16', queries: 200, conversions: 0 });
  const r = await service.submitChat({ userId: 'u1', message: 'q' });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'quota_exceeded');
  assert.equal((db.data.quotaLedger || []).length, 0);
});

test('refund after Lagos midnight is effective on the new day, one unit only', async () => {
  const { db, service, advance } = svc({
    tier: 'jjc', start: '2026-12-16T22:30:00Z', // 23:30 WAT
    ai: async () => ({ mode: 'vendor-error', provider: 'gemini', status: 503, error: 'vendor_http_503', reply: null }),
  });
  const q = await service.submitChat({ userId: 'u1', message: 'q' });
  assert.equal(q.status, 'queued');
  advance(2 * 60 * 60 * 1000); // 01:30 WAT next day
  await service.processDue();
  assert.equal(refunds(db).length, 1);
  assert.equal(refunds(db)[0].chargeDay, '2026-12-16');
  assert.equal(refunds(db)[0].day, '2026-12-17');
  const view = service.quotaView('u1', 'jjc');
  assert.equal(view.queries.used, 0);
  assert.equal(view.queries.remaining, view.queries.limit + 1);
});

test('reconciler refunds a lost worker once and leaves a live job alone', async () => {
  const { db, service, advance } = svc({ tier: 'jjc', ai: async () => ({ mode: 'vendor', reply: 'x' }) });
  await service.submitChat({ userId: 'u1', message: 'q' });
  const job = db.data.chatJobs[0];
  job.status = 'processing';
  job.processingStartedAt = Date.parse('2026-12-16T12:00:00Z');
  service.reconcileQuotaRefunds();
  assert.equal(refunds(db).length, 0, 'inside its lease, no refund');
  advance(16 * 60 * 1000);
  service.reconcileQuotaRefunds();
  service.reconcileQuotaRefunds();
  assert.equal(refunds(db).length, 1);
  assert.equal(refunds(db)[0].reason, 'worker_lost');
  assert.equal(service.quotaView('u1', 'jjc').queries.used, 0);
});

test('conversion attempts still charge on any attempt, no chat refund', async () => {
  const { db, service } = svc({
    ai: async () => ({ mode: 'vendor-error', provider: 'gemini', status: 503, error: 'vendor_http_503', reply: null }),
  });
  const r = await service.submitChat({ userId: 'u1', message: 'convert this', action: 'convert' });
  assert.equal(r.quota.conversions.used, 1);
  assert.equal(refunds(db).length, 0);
});
