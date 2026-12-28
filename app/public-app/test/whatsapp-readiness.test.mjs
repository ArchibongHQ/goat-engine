// WhatsApp provider readiness owner tests, lane 4569.
// Failing-first basis, lane 4565 slice 1: config presence alone must never
// read ready. Only a dated readback record for the same route verifies.
import test from 'node:test';
import assert from 'node:assert/strict';
import { whatsappReadiness } from '../whatsapp-readiness.mjs';

const NOW = new Date('2026-12-28T04:48:00+01:00');
const CONFIG = { route: 'meta-cloud-api', hasPhoneNumberId: true, hasTemplateName: true };
const RECORD = {
  ok: true,
  route: 'meta-cloud-api',
  verifiedAt: '2026-12-27T10:00:00+01:00',
  businessAccount: 'present',
  displayName: 'present',
  messagingLimit: '250',
  qualityRating: 'green',
};

test('no config reads not_configured with missing names', () => {
  const r = whatsappReadiness({}, null, NOW);
  assert.equal(r.state, 'not_configured');
  assert.equal(r.ready, false);
  assert.equal(r.reason, 'provider_not_configured');
  assert.deepEqual(r.missing, ['route', 'phoneNumberId', 'templateName']);
});

test('config presence alone never reads ready', () => {
  const r = whatsappReadiness(CONFIG, null, NOW);
  assert.equal(r.state, 'configured_not_verified');
  assert.equal(r.ready, false);
  assert.equal(r.reason, 'verified_record_missing');
  assert.equal(r.lastVerifiedAt, null);
});

test('placeholder route never reads ready even with a record', () => {
  const r = whatsappReadiness({ ...CONFIG, route: 'placeholder' }, { ...RECORD, route: 'placeholder' }, NOW);
  assert.equal(r.ready, false);
  assert.equal(r.reason, 'placeholder_never_ready');
});

test('failed, mismatched, undated and future records stay unverified', () => {
  assert.equal(whatsappReadiness(CONFIG, { ...RECORD, ok: false }, NOW).reason, 'verified_record_failed');
  assert.equal(whatsappReadiness(CONFIG, { ...RECORD, route: 'other-provider' }, NOW).reason, 'verified_record_route_mismatch');
  assert.equal(whatsappReadiness(CONFIG, { ...RECORD, verifiedAt: 'not-a-date' }, NOW).reason, 'verified_record_date_invalid');
  assert.equal(whatsappReadiness(CONFIG, { ...RECORD, verifiedAt: '2026-12-29T10:00:00+01:00' }, NOW).reason, 'verified_record_date_future');
});

test('record missing readback fields stays unverified and names them', () => {
  const r = whatsappReadiness(CONFIG, { ...RECORD, qualityRating: '' }, NOW);
  assert.equal(r.state, 'configured_not_verified');
  assert.equal(r.reason, 'verified_record_fields_missing');
  assert.deepEqual(r.missing, ['qualityRating']);
});

test('dated readback for the same route verifies, names only', () => {
  const r = whatsappReadiness(CONFIG, RECORD, NOW);
  assert.equal(r.state, 'verified');
  assert.equal(r.ready, true);
  assert.equal(r.route, 'meta-cloud-api');
  assert.equal(r.lastVerifiedAt, '2026-12-27T10:00:00+01:00');
  assert.equal(r.reason, null);
  const text = JSON.stringify(r);
  assert.equal(/token|secret|password/i.test(text), false);
});
