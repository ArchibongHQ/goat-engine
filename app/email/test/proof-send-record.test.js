import { test } from 'node:test';
import assert from 'node:assert';
import { proofSendRecord } from '../src/proof-send-record.js';

const NOW = new Date('2026-12-28T04:30:00Z');
const REC = {
  sender: 'welcome@oddxg.example',
  recipient: 'owner@example.net',
  template: 'welcome',
  providerId: 'msg_123',
  sentAt: '2026-12-28T04:00:00Z',
  placement: 'inbox',
  headers: { spf: 'pass', dkim: 'pass', dmarc: 'pass', domain: 'oddxg.example' },
  checkedAt: '2026-12-28T04:10:00Z',
};

test('inbox placement with passing headers from the sender domain proves delivery', () => {
  const r = proofSendRecord(REC, NOW);
  assert.equal(r.state, 'delivered_proven');
  assert.equal(r.delivered, true);
  assert.equal(r.reason, null);
  assert.equal(r.providerId, 'msg_123');
});

test('provider id and queued state alone never read delivered', () => {
  const r = proofSendRecord({ ...REC, placement: 'unknown', headers: null, checkedAt: null, event: { type: 'queued' } }, NOW);
  assert.equal(r.state, 'sent_not_delivered');
  assert.equal(r.delivered, false);
  assert.ok(r.missing.includes('placement'));
  assert.ok(r.missing.includes('headers.spf'));
});

test('spam placement or a failed header never reads delivered', () => {
  assert.equal(proofSendRecord({ ...REC, placement: 'spam' }, NOW).delivered, false);
  const r = proofSendRecord({ ...REC, headers: { ...REC.headers, dkim: 'fail' } }, NOW);
  assert.equal(r.state, 'sent_not_delivered');
  assert.ok(r.missing.includes('headers.dkim'));
});

test('header domain must match the sender domain', () => {
  const r = proofSendRecord({ ...REC, headers: { ...REC.headers, domain: 'other.example' } }, NOW);
  assert.equal(r.delivered, false);
  assert.equal(r.reason, 'header_domain_mismatch');
});

test('delivered event with matching provider id and passing headers proves delivery', () => {
  const r = proofSendRecord({
    ...REC,
    placement: 'unknown',
    event: { type: 'delivered', providerId: 'msg_123', at: '2026-12-28T04:05:00Z' },
  }, NOW);
  assert.equal(r.state, 'delivered_proven');
  const wrong = proofSendRecord({
    ...REC,
    placement: 'unknown',
    event: { type: 'delivered', providerId: 'msg_other', at: '2026-12-28T04:05:00Z' },
  }, NOW);
  assert.equal(wrong.delivered, false);
});

test('bounced or complained event reads failed, never delivered', () => {
  for (const type of ['bounced', 'complained']) {
    const r = proofSendRecord({ ...REC, event: { type, providerId: 'msg_123', at: '2026-12-28T04:05:00Z' } }, NOW);
    assert.equal(r.state, 'failed', type);
    assert.equal(r.delivered, false, type);
  }
});

test('placeholder sender, missing fields and future dates read invalid by name', () => {
  assert.equal(proofSendRecord({ ...REC, sender: 'onboarding@resend.dev' }, NOW).state, 'invalid');
  assert.deepEqual(proofSendRecord({}, NOW).missing, ['sender', 'recipient', 'template', 'providerId', 'sentAt']);
  assert.equal(proofSendRecord({ ...REC, sentAt: '2026-12-29T04:00:00Z' }, NOW).reason, 'sent_at_future');
  assert.equal(proofSendRecord(null, NOW).state, 'invalid');
});

test('undated or early check never proves delivery', () => {
  assert.equal(proofSendRecord({ ...REC, checkedAt: null }, NOW).delivered, false);
  assert.equal(proofSendRecord({ ...REC, checkedAt: '2026-12-28T03:00:00Z' }, NOW).delivered, false);
});
