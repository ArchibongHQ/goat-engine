// Counsel8 decisions, 17 Dec 2026, text approved 18 Dec 2026.
// Placeholders stay bracketed and lawyer review comes before
// live money scale. No stronger legal claim is made here.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { COUNSEL8, BLOCKED_COUNTRIES, countryGate, oneTickBox, retentionDueAt } from '../legal/policy.mjs';
import { canCheckout, isCountryAllowed, CONSENT } from '../beta-ux/ux-core.mjs';
import { validateConsent, CONSENT_FIELDS } from '../qqueue/ux-eng-legal/src/consent.mjs';
import * as money from '../qqueue/money-data/src/index.mjs';
import { LICENCE_REGISTER } from '../beta-ops/src/ops-security.mjs';
import { createPayments } from '../payments/payments.mjs';
import { createApp } from '../public-app/server.mjs';

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');

test('84 draft legal shell, approved text, lawyer review before live money', () => {
  assert.equal(COUNSEL8.legalStatus, 'draft_lawyer_later');
  const drafts = ['TERMS', 'PRIVACY', 'REFUND', 'RESPONSIBLE-USE']
    .map((n) => read(`../legal/${n}-DRAFT.md`)).join('\n');
  assert.match(drafts, /DRAFT/);
  assert.match(drafts, /lawyer later/i);
  assert.match(drafts, /Approved legal text, 18 December 2026/);
  assert.match(drafts, /Lawyer review comes before live money/);
  assert.match(drafts, /completed from verified records before live money/);
  assert.doesNotMatch(drafts, /\[COUNSEL:|PENDING COUNSEL|counsel has redlined/);
  assert.doesNotMatch(drafts, /Bundles 90 days|chat traces 180 days/);
});

test('86 worldwide except blocked list, in code', () => {
  assert.deepEqual(BLOCKED_COUNTRIES, []);
  for (const c of ['NG', 'GH', 'KE', 'GB', 'US']) assert.equal(countryGate({ country: c }).allowed, true, c);
  assert.equal(countryGate({ country: 'GH', blocked: ['GH'] }).allowed, false);
  assert.equal(countryGate({ country: 'NGA' }).allowed, false);
  assert.equal(countryGate({}).allowed, false);
  assert.equal(isCountryAllowed('GH'), true);
  assert.equal(isCountryAllowed('NGA'), false);
});

test('104 no refunds, credit only, except where law requires', () => {
  for (const reason of ['duplicate_charge', 'never_activated', 'service_outage']) {
    const d = money.refundDecision({ reason, amountKobo: 500 });
    assert.equal(d.decision, 'credit_only', reason);
    assert.equal(d.amountKobo, 0, reason);
  }
  assert.equal(money.refundDecision({ reason: 'duplicate_charge', amountKobo: 500, lawRequiresRefund: true }).decision, 'refund_full');
  assert.equal(money.refundDecision({ reason: 'changed_mind', amountKobo: 500, passUsed: true }).decision, 'decline');
  const pay = createPayments({ webhookSecret: 'x', confirmSecret: 'y' });
  assert.match(pay.howBillingWorks().refunds, /no refunds, credit only/i);
  assert.doesNotMatch(pay.howBillingWorks().refunds, /counsel/i);
});

test('107 no KYC at all, Clerk sign-in with phone and username allowed', () => {
  assert.equal(COUNSEL8.kyc, 'none');
  assert.equal(COUNSEL8.signIn, 'clerk_google_apple_facebook_x_phone_username');
  assert.equal(COUNSEL8.passwordSignIn, false);
  assert.equal(COUNSEL8.emailCodeSignIn, false);
  assert.equal('kycRequirement' in money, false);
  assert.equal('KYC_TIERS' in money, false);
  assert.doesNotMatch(read('../qqueue/money-data/src/index.mjs'), /government_id|KYC tiers|KYC vendor/);
});

test('119 keep everything 2 years, erasure plan says so', () => {
  assert.equal(COUNSEL8.retentionYears, 2);
  assert.equal(retentionDueAt('2026-12-17T00:00:00Z'), '2028-12-17T00:00:00.000Z');
  for (const [cat, rule] of Object.entries(money.RETENTION)) assert.equal(rule.days, 730, cat);
  assert.equal(money.retentionDue('chat_history', '2024-12-17T00:00:00Z', { now: '2026-12-17T00:00:00Z' }).due, true);
  assert.equal(money.retentionDue('chat_history', '2025-12-17T00:00:00Z', { now: '2026-12-17T00:00:00Z' }).due, false);
  assert.match(money.erasurePlan({ userId: 'u1' }).steps.join(' '), /2 years/);
  assert.doesNotMatch(JSON.stringify(money.erasurePlan({ userId: 'u1' })), /counsel/i);
});

test('122 any public data, operator carries the risk', () => {
  assert.equal(COUNSEL8.dataSources, 'any_public_data_operator_risk');
  const lic = new money.LicenceRegister();
  lic.add({ name: 'public fixtures', kind: 'data-source', licence: 'unknown' });
  assert.equal(lic.shipReady().ok, true);
  lic.add({ name: 'gpl lib', kind: 'dependency', licence: 'GPL-3.0' });
  assert.equal(lic.shipReady().ok, false);
  for (const row of LICENCE_REGISTER) assert.doesNotMatch(row.risk, /counsel/i, row.source);
});

test('169 one tick box for all consent, nothing pre-ticked', () => {
  assert.deepEqual(Object.keys(CONSENT_FIELDS), ['legalAccept']);
  assert.equal(validateConsent({ legalAccept: true }, { paying: true }).ok, true);
  assert.equal(validateConsent({ age18: true, analytics: true }, { paying: true }).ok, false);
  assert.equal(validateConsent({ legalAccept: 'true' }, { paying: true }).ok, false);
  assert.equal(oneTickBox(true), true);
  assert.equal(oneTickBox('true'), false);
  assert.equal(CONSENT.length, 1);
  assert.equal(CONSENT[0].defaultChecked, false);
  assert.equal(canCheckout({ consent: true, country: 'GH' }), true);
  assert.equal(canCheckout({ consent: { 'age-18': true, terms: true, beta: true }, country: 'NG' }), false);
  const html = read('../beta-ux/index.html');
  assert.equal((html.match(/id="consent-/g) || []).length, 1);
  assert.doesNotMatch(html, /waitlist|not open in your country|Draft for counsel/i);
});

test('206 beta chats logged, Terms accepted before pay or chat', async () => {
  const server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, body, token) => {
    const r = await fetch(base + path, { method: 'POST',
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try {
    const reg = await call('/api/auth/register', { email: 'c8@example.invalid', password: 'password123', ageDeclared18: true });
    const token = reg.body.token;
    assert.equal((await call('/api/billing/checkout', { tier: 'jjc', days: 1, provider: 'paystack', country: 'GH' }, token)).status, 403);
    assert.equal((await call('/api/payments/checkout', { tier: 'jjc', days: 1, provider: 'paystack', country: 'GH' }, token)).status, 403);
    assert.equal((await call('/api/chat', { message: 'hello' }, token)).status, 403);
    const accept = await call('/api/auth/legal-accept', { legalVersion: '2026-12-draft' }, token);
    assert.equal(accept.status, 200, JSON.stringify(accept.body));
    assert.equal((await call('/api/billing/checkout', { tier: 'jjc', days: 1, provider: 'paystack', country: 'NGA' }, token)).status, 422);
    const co = await call('/api/billing/checkout', { tier: 'odogwu', days: 1, provider: 'paystack', country: 'GH' }, token);
    assert.equal(co.body.ok, true, JSON.stringify(co.body));
    const co2 = await call('/api/payments/checkout', { tier: 'odogwu', days: 1, provider: 'paystack', country: 'GH' }, token);
    assert.equal(co2.body.ok, true, JSON.stringify(co2.body));
    const sim = await call('/api/payments/simulate-success', { reference: co2.body.checkout.reference });
    assert.equal(sim.body.ok, true, JSON.stringify(sim.body));
    const chat = await call('/api/chat', { message: 'best pick today' }, token);
    assert.equal(chat.body.ok, true, JSON.stringify(chat.body));
    const hist = await fetch(`${base}/api/chat/history`, { headers: { authorization: `Bearer ${token}` } });
    const rows = (await hist.json()).history;
    assert.ok(rows.some((r) => r.message === 'best pick today'), 'beta chat is logged');
  } finally { server.close(); }
});
