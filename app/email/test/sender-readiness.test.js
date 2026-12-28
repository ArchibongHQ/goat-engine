import { test } from 'node:test';
import assert from 'node:assert';
import { resendSenderReadiness } from '../src/sender-readiness.js';

const NOW = new Date('2026-12-28T04:00:00Z');
const CFG = { hasApiKey: true, from: 'welcome@oddxg.example' };
const REC = {
  ok: true,
  sender: 'welcome@oddxg.example',
  domain: 'oddxg.example',
  spf: 'verified',
  dkim: 'verified',
  dmarc: 'verified',
  verifiedAt: '2026-12-27T10:00:00Z',
};

test('configured alone never reads ready', () => {
  const r = resendSenderReadiness(CFG, null, NOW);
  assert.equal(r.state, 'configured_not_verified');
  assert.equal(r.ready, false);
  assert.equal(r.reason, 'verified_record_missing');
});

test('missing key presence or sender reads not_configured by name', () => {
  assert.deepEqual(resendSenderReadiness({}, REC, NOW).missing, ['apiKey', 'from']);
  assert.equal(resendSenderReadiness({ hasApiKey: true, from: 'nope' }, REC, NOW).state, 'not_configured');
  assert.equal(resendSenderReadiness(null, null, NOW).ready, false);
});

test('placeholder and onboarding senders never read ready', () => {
  for (const from of ['onboarding@resend.dev', 'placeholder@oddxg.example']) {
    const r = resendSenderReadiness({ hasApiKey: true, from }, { ...REC, sender: from }, NOW);
    assert.equal(r.ready, false, from);
    assert.equal(r.reason, 'placeholder_never_ready', from);
  }
});

test('dated verified record for the same sender and domain reads verified', () => {
  const r = resendSenderReadiness(CFG, REC, NOW);
  assert.equal(r.state, 'verified');
  assert.equal(r.ready, true);
  assert.equal(r.reason, null);
  assert.equal(r.lastVerifiedAt, REC.verifiedAt);
  assert.equal(r.sender, CFG.from);
});

test('record gaps refuse by name, never ready', () => {
  const cases = [
    [{ ...REC, ok: false }, 'verified_record_failed'],
    [{ ...REC, sender: 'receipts@oddxg.example' }, 'verified_record_sender_mismatch'],
    [{ ...REC, domain: 'other.example' }, 'verified_record_domain_mismatch'],
    [{ ...REC, spf: 'pending' }, 'verified_record_dns_unverified'],
    [{ ...REC, dkim: undefined }, 'verified_record_dns_unverified'],
    [{ ...REC, dmarc: 'none' }, 'verified_record_dns_unverified'],
    [{ ...REC, verifiedAt: 'not-a-date' }, 'verified_record_date_invalid'],
    [{ ...REC, verifiedAt: '2026-12-29T10:00:00Z' }, 'verified_record_date_future'],
  ];
  for (const [rec, reason] of cases) {
    const r = resendSenderReadiness(CFG, rec, NOW);
    assert.equal(r.ready, false, reason);
    assert.equal(r.reason, reason);
  }
});

test('no credential value is accepted into or returned from the summary', () => {
  const r = resendSenderReadiness({ ...CFG, apiKey: 'should-not-echo' }, REC, NOW);
  assert.equal(JSON.stringify(r).includes('should-not-echo'), false);
});
